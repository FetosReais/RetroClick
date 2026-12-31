mod history;
#[cfg(windows)]
mod setup;
#[cfg(windows)]
mod tray;
use history::History;
use interprocess::local_socket::{prelude::*, ListenerOptions, Name, Stream};
use rand::{distributions::Alphanumeric, Rng};
use serde_json::{json, Value};
use std::{
    env, fs,
    io::{self, Read, Write},
    path::PathBuf,
    process::Command,
    sync::{Arc, Mutex},
    thread,
    time::{Duration, SystemTime, UNIX_EPOCH},
};

fn now() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_millis() as u64
}
fn err() -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, "invalid packet")
}
fn read_frame(r: &mut impl Read) -> io::Result<Vec<u8>> {
    let mut n = [0; 4];
    r.read_exact(&mut n)?;
    let len = u32::from_ne_bytes(n) as usize;
    if len == 0 || len > 2_000_000 {
        return Err(err());
    }
    let mut data = vec![0; len];
    r.read_exact(&mut data)?;
    Ok(data)
}
fn read(r: &mut impl Read) -> io::Result<Value> {
    serde_json::from_slice(&read_frame(r)?).map_err(|_| err())
}
fn send(w: &mut impl Write, v: &Value) -> io::Result<()> {
    write_frame(w, &serde_json::to_vec(v)?)
}
fn write_frame(w: &mut impl Write, data: &[u8]) -> io::Result<()> {
    if data.len() > 2_000_000 {
        return Err(err());
    }
    w.write_all(&(data.len() as u32).to_ne_bytes())?;
    w.write_all(data)?;
    w.flush()
}
fn folder() -> io::Result<PathBuf> {
    let dir = if let Some(s) = env::var_os("RETROCLICK_HOME") {
        PathBuf::from(s)
    } else if cfg!(windows) {
        PathBuf::from(env::var_os("LOCALAPPDATA").ok_or_else(err)?).join("RetroClick")
    } else {
        PathBuf::from(env::var_os("HOME").ok_or_else(err)?).join(".retroclick")
    };
    fs::create_dir_all(&dir)?;
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        fs::set_permissions(&dir, fs::Permissions::from_mode(0o700))?;
    }
    Ok(dir)
}
fn endpoint() -> io::Result<Name<'static>> {
    let dir = folder()?;
    #[cfg(windows)]
    {
        let key = fs::read_to_string(dir.join("endpoint"))?;
        if key.len() != 40 || !key.bytes().all(|b| b.is_ascii_alphanumeric()) {
            return Err(err());
        }
        format!("retroclick-{key}").to_ns_name::<interprocess::local_socket::GenericNamespaced>()
    }
    #[cfg(unix)]
    {
        dir.join("history.sock")
            .to_fs_name::<interprocess::local_socket::GenericFilePath>()
    }
}
#[derive(Default)]
struct State {
    history: History,
    clients: usize,
    profiles: std::collections::HashMap<String, usize>,
    last: u64,
}
fn handle(mut stream: Stream, state: Arc<Mutex<State>>, secret: String) -> io::Result<()> {
    let hello = read(&mut stream)?;
    if hello["auth"] != secret {
        return Err(err());
    }
    let profile = hello["profile"].as_str().ok_or_else(err)?.to_owned();
    if profile.len() != 36 || !profile.bytes().all(|x| x.is_ascii_hexdigit() || x == b'-') {
        return Err(err());
    }
    {
        let mut s = state.lock().unwrap();
        s.clients += 1;
        *s.profiles.entry(profile.clone()).or_default() += 1;
    }
    let result = (|| -> io::Result<()> {
        loop {
            let req = read(&mut stream)?;
            let response = state.lock().unwrap().history.request(&profile, &req, now());
            send(&mut stream, &response)?;
        }
    })();
    let mut s = state.lock().unwrap();
    s.clients -= 1;
    s.last = now();
    let count = s.profiles.get_mut(&profile).unwrap();
    *count -= 1;
    if *count == 0 {
        s.profiles.remove(&profile);
        s.history.disconnect(&profile)
    }
    result
}
fn random_key() -> String {
    rand::thread_rng()
        .sample_iter(Alphanumeric)
        .take(40)
        .map(char::from)
        .collect()
}
fn daemon() -> io::Result<()> {
    let dir = folder()?;
    let lock = fs::OpenOptions::new()
        .create(true)
        .truncate(false)
        .read(true)
        .write(true)
        .open(dir.join("instance.lock"))?;
    if fs2::FileExt::try_lock_exclusive(&lock).is_err() {
        return Ok(());
    }
    let secret = random_key();
    fs::write(dir.join("auth"), &secret)?;
    #[cfg(windows)]
    fs::write(dir.join("endpoint"), random_key())?;
    let listener = ListenerOptions::new()
        .name(endpoint()?)
        .try_overwrite(true)
        .create_sync()?;
    let state = Arc::new(Mutex::new(State {
        last: now(),
        ..State::default()
    }));
    let sweep = state.clone();
    let resident = env::args().any(|x| x == "--resident");
    #[cfg(windows)]
    let tray = if env::var_os("RETROCLICK_HOME").is_none() {
        tray::start()
    } else {
        None
    };
    thread::spawn(move || loop {
        thread::sleep(Duration::from_millis(500));
        let mut s = sweep.lock().unwrap();
        s.history.sweep(now());
        if !resident
            && s.clients == 0
            && now().saturating_sub(s.last) > 2500
            && !s.history.keep_alive()
        {
            #[cfg(windows)]
            if let Some(window) = tray {
                tray::remove(window);
            }
            std::process::exit(0)
        }
    });
    for stream in listener.incoming().flatten() {
        let s = state.clone();
        let token = secret.clone();
        thread::spawn(move || {
            let _ = handle(stream, s, token);
        });
    }
    Ok(())
}
fn spawn_daemon(mode: &str) -> io::Result<()> {
    use std::process::Stdio;
    let mut c = Command::new(env::current_exe()?);
    c.arg(mode)
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        if c.creation_flags(0x09000000).spawn().is_ok() {
            return Ok(());
        }
        c.creation_flags(0x08000000);
    }
    #[cfg(unix)]
    {
        use std::os::unix::process::CommandExt;
        c.process_group(0);
    }
    c.spawn()?;
    Ok(())
}
// Native hosts can only send a 1 MiB message to the browser. Negotiate direct
// JSON for normal replies and keep the legacy chunks for large results and v1 clients.
fn reply(w: &mut impl Write, id: u64, data: &[u8], direct: bool) -> io::Result<()> {
    use base64::{engine::general_purpose::STANDARD, Engine};
    if direct && data.len() <= 1_000_000 {
        let prefix = format!(r#"{{"rid":{id},"value":"#);
        let len = prefix.len() + data.len() + 1;
        w.write_all(&(len as u32).to_ne_bytes())?;
        w.write_all(prefix.as_bytes())?;
        w.write_all(data)?;
        w.write_all(b"}")?;
        return w.flush();
    }
    for (i, chunk) in data.chunks(180_000).enumerate() {
        send(
            w,
            &json!({"rid":id,"seq":i,"last":(i+1)*180_000>=data.len(),"data":STANDARD.encode(chunk)}),
        )?;
    }
    Ok(())
}
fn bridge() -> io::Result<()> {
    let mut input = io::stdin().lock();
    let mut output = io::stdout().lock();
    let first = read(&mut input)?;
    if first["op"] != "hello" || first["v"] != 1 {
        return Err(err());
    }
    let mut tries = 0;
    let mut sock = loop {
        if let Ok(s) = endpoint().and_then(Stream::connect) {
            break s;
        }
        if tries == 0 || tries == 30 {
            spawn_daemon("--daemon")?
        }
        tries += 1;
        if tries > 60 {
            return Err(err());
        }
        thread::sleep(Duration::from_millis(60))
    };
    let secret = fs::read_to_string(folder()?.join("auth"))?;
    send(
        &mut sock,
        &json!({"auth":secret,"profile":first["profile"]}),
    )?;
    let direct = first["direct"] == true;
    let mut packet = first;
    loop {
        let id = packet["rid"].as_u64().ok_or_else(err)?;
        send(&mut sock, &packet)?;
        let data = read_frame(&mut sock)?;
        reply(&mut output, id, &data, direct)?;
        // A complete frame with malformed JSON is recoverable. Never guess
        // which pending request it belonged to. Broken framing still fails shut.
        loop {
            let bytes = read_frame(&mut input)?;
            if let Ok(next) = serde_json::from_slice::<Value>(&bytes) {
                if next["rid"].as_u64().is_some() {
                    packet = next;
                    break;
                }
            }
            reply(&mut output, 0, br#"{"error":"invalid"}"#, direct)?;
        }
    }
}
fn main() -> io::Result<()> {
    match env::args().nth(1).as_deref() {
        Some("--login") => spawn_daemon("--resident"),
        Some("--daemon" | "--resident") => daemon(),
        Some("--version") => {
            println!("RetroClick {}", env!("CARGO_PKG_VERSION"));
            Ok(())
        }
        #[cfg(windows)]
        None if std::io::IsTerminal::is_terminal(&io::stdin()) => setup::interactive(),
        _ => match bridge() {
            Err(e) if e.kind() == io::ErrorKind::UnexpectedEof => Ok(()),
            v => v,
        },
    }
}

#[cfg(test)]
mod wire_tests {
    use super::*;
    use base64::{engine::general_purpose::STANDARD, Engine};
    use std::io::Cursor;
    #[test]
    fn both_encodings_preserve_json_and_bound_native_frames() {
        for len in [0, 150_002, 999_945, 1_080_000] {
            let expected = json!({"scene":{"title":"Foguete 🌙","image":"x".repeat(len)}});
            let bytes = serde_json::to_vec(&expected).unwrap();
            for direct in [false, true] {
                let mut transport = Vec::new();
                reply(&mut transport, u64::MAX, &bytes, direct).unwrap();
                let mut input = Cursor::new(transport);
                let mut restored = Vec::new();
                let mut seq = 0;
                loop {
                    let frame = read_frame(&mut input).unwrap();
                    assert!(frame.len() < 1024 * 1024);
                    let v: Value = serde_json::from_slice(&frame).unwrap();
                    assert_eq!(v["rid"], u64::MAX);
                    if direct && bytes.len() <= 1_000_000 {
                        assert_eq!(v["value"], expected);
                        break;
                    }
                    assert_eq!(v["seq"], seq);
                    seq += 1;
                    restored.extend(STANDARD.decode(v["data"].as_str().unwrap()).unwrap());
                    if v["last"] == true {
                        assert_eq!(bytes, restored);
                        break;
                    }
                }
                assert_eq!(input.position() as usize, input.get_ref().len());
            }
        }
    }
    #[test]
    fn rejects_bad_packets() {
        for n in [0u32, 10, 2_000_001] {
            assert!(read_frame(&mut &n.to_ne_bytes()[..]).is_err());
        }
    }
}
