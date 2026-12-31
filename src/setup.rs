//! Interactive launch only. Native messaging uses redirected stdin and never shows setup.
use serde_json::json;
use std::{env, fs, io, path::Path, ptr::null_mut};
use windows_sys::{core::w, Win32::UI::WindowsAndMessaging::*};
use winreg::{enums::HKEY_CURRENT_USER, RegKey};

const NAME: &str = "app.retroclick.local";
const VENDORS: [&str; 6] = [
    r"Google\Chrome",
    "Chromium",
    "Microsoft\\Edge",
    r"BraveSoftware\Brave-Browser",
    "Opera Software",
    "Mozilla",
];

fn install(source: &Path, root: &Path, software: &RegKey) -> io::Result<()> {
    let exe = root.join("retroclick.exe");
    if source == exe {
        return Err(io::Error::other("Use o executável da pasta extraída."));
    }
    let mut targets = Vec::new();
    for vendor in VENDORS {
        let key = format!(r"{vendor}\NativeMessagingHosts\{NAME}");
        let path = root.join(if vendor == "Mozilla" {
            "firefox.json"
        } else {
            "chromium.json"
        });
        let dest = path
            .to_str()
            .ok_or_else(|| io::Error::other("Caminho inválido."))?
            .to_owned();
        match software.open_subkey(&key) {
            Ok(old) => {
                let value: String = old.get_value("")?;
                if value != dest {
                    return Err(io::Error::other(
                        "Já existe outro registro do RetroClick. Nenhum arquivo foi alterado.",
                    ));
                }
            }
            Err(e) if e.kind() == io::ErrorKind::NotFound => {}
            Err(e) => return Err(e),
        }
        targets.push((key, dest));
    }
    fs::create_dir_all(root)?;
    // A running Windows host locks the executable. Fail before changing any registrations.
    fs::copy(source, &exe)?;
    for file in ["chromium.json", "firefox.json"] {
        let mut manifest =
            json!({"type":"stdio","path":exe,"description":"RetroClick local history","name":NAME});
        if file == "firefox.json" {
            manifest["allowed_extensions"] = json!(["retroclick@retroclick.local"]);
        } else {
            manifest["allowed_origins"] =
                json!(["chrome-extension://lgchdcpcjlffojcfehlnnpmblnpcdnng/"]);
        }
        fs::write(root.join(file), serde_json::to_vec_pretty(&manifest)?)?;
    }
    for (path, value) in targets {
        software.create_subkey(path)?.0.set_value("", &value)?;
    }
    Ok(())
}
fn dialog(text: &str, style: u32) -> i32 {
    let msg: Vec<u16> = text.encode_utf16().chain([0]).collect();
    // SAFETY: both strings are NUL-terminated and live until the modal returns.
    unsafe {
        MessageBoxW(
            null_mut(),
            msg.as_ptr(),
            w!("RetroClick 0.5 · Prévia local"),
            style,
        )
    }
}
pub fn interactive() -> io::Result<()> {
    let source = env::current_exe()?;
    let base = source.parent().ok_or_else(super::err)?;
    let root = std::path::PathBuf::from(env::var_os("LOCALAPPDATA").ok_or_else(super::err)?)
        .join("RetroClick");
    let ext = base.join("chromium");
    if !ext.join("manifest.json").is_file() {
        dialog("Abra a extensão pelo ícone do navegador. Para instalar ou atualizar, extraia o ZIP completo e abra o retroclick.exe ao lado da pasta chromium.",MB_OK|MB_ICONINFORMATION);
        return Ok(());
    }
    if dialog(&format!("Instalar ou atualizar o RetroClick nesta conta?\n\nO aplicativo e dois arquivos de conexão serão copiados para\n{}\n\nO instalador registra a conexão local dos navegadores no Windows. A extensão é carregada à parte. O início automático e as permissões dos sites não serão alterados.\n\nPrévia sem assinatura. Use um perfil de teste.",root.display()),MB_YESNO|MB_ICONQUESTION|MB_DEFBUTTON2)!=IDYES{return Ok(())}
    let result = RegKey::predef(HKEY_CURRENT_USER)
        .open_subkey_with_flags(
            "Software",
            winreg::enums::KEY_READ | winreg::enums::KEY_WRITE,
        )
        .and_then(|software| install(&source, &root, &software));
    match result {
        Ok(()) => {
            dialog(&format!("Aplicativo instalado. A extensão vai iniciá-lo quando necessário.\n\n1. Abra brave://extensions ou chrome://extensions em um perfil de teste.\n2. Ative o modo do desenvolvedor e escolha Carregar sem compactação.\n3. Selecione esta pasta e mantenha-a no lugar\n\n{}\n\nSe já usa a extensão, recarregue a versão atualizada. Consulte LEIA-ME.txt para testar com o feed local.",ext.display()),MB_OK|MB_ICONINFORMATION);
        }
        Err(e) => {
            dialog(&format!("Não foi possível concluir a instalação.\n\n{e}\n\nSe o RetroClick estiver em uso, feche o navegador de teste e saia pelo ícone na bandeja antes de tentar de novo."),MB_OK|MB_ICONERROR);
        }
    }
    Ok(())
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn isolated_setup_update_and_conflict() {
        let name = format!("RetroClickTest_{}", super::super::random_key());
        let dir = env::temp_dir().join(&name);
        let hkcu = RegKey::predef(HKEY_CURRENT_USER);
        let key = format!("Software\\{name}");
        let isolated = hkcu.create_subkey(&key).unwrap().0;
        fs::create_dir(&dir).unwrap();
        let source = dir.join("stub");
        fs::write(&source, b"fake").unwrap();
        let root = dir.join("target");
        install(&source, &root, &isolated).unwrap();
        install(&source, &root, &isolated).unwrap();
        for v in VENDORS {
            let handle = isolated
                .open_subkey_with_flags(
                    format!(r"{v}\NativeMessagingHosts\{NAME}"),
                    winreg::enums::KEY_ALL_ACCESS,
                )
                .unwrap();
            let path: String = handle.get_value("").unwrap();
            let value: serde_json::Value =
                serde_json::from_slice(&fs::read(path).unwrap()).unwrap();
            assert_eq!(value["path"], json!(root.join("retroclick.exe")));
            assert_eq!(value["name"], NAME);
            assert!(value[if v == "Mozilla" {
                "allowed_extensions"
            } else {
                "allowed_origins"
            }]
            .is_array());
            handle.set_value("", &"foreign").unwrap();
        }
        fs::write(&source, b"different").unwrap();
        assert!(install(&source, &root, &isolated).is_err());
        assert_eq!(fs::read(root.join("retroclick.exe")).unwrap(), b"fake");
        drop(isolated);
        hkcu.delete_subkey_all(&key).unwrap();
        assert_eq!(dir.parent(), Some(env::temp_dir().as_path()));
        fs::remove_dir_all(dir).unwrap();
    }
}
