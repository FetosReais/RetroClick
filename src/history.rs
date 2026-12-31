use base64::{engine::general_purpose::STANDARD, Engine};
use flate2::{read::ZlibDecoder, write::ZlibEncoder, Compression};
use image::{codecs::jpeg::JpegEncoder, ImageReader};
use serde_json::{json, Value as V};
use std::hash::{DefaultHasher, Hash, Hasher};
use std::io::Cursor;
use std::sync::{
    atomic::{AtomicUsize, Ordering},
    Arc, Weak,
};

const JPEG: &str = "data:image/jpeg;base64,";
// Frames own the bytes. The lookup table cannot keep an expired thumbnail alive.
struct Photo {
    profile: Box<str>,
    data: Box<[u8]>,
    budget: Arc<AtomicUsize>,
}
impl Photo {
    fn cost(&self) -> usize {
        self.data.len() + self.profile.len() + 128
    }
}
impl Drop for Photo {
    fn drop(&mut self) {
        self.budget.fetch_sub(self.cost(), Ordering::Relaxed);
    }
}
#[derive(Default)]
struct Pool {
    cache: HashMap<u64, Weak<Photo>>,
    bytes: Arc<AtomicUsize>,
}
impl Pool {
    fn usage(&self) -> usize {
        self.bytes.load(Ordering::Relaxed)
    }
    fn intern(&mut self, p: &str, data: Vec<u8>) -> Arc<Photo> {
        let mut hash = DefaultHasher::new();
        (p, &data).hash(&mut hash);
        let key = hash.finish();
        if let Some(found) = self.cache.get(&key).and_then(Weak::upgrade) {
            if found.profile.as_ref() == p && found.data.as_ref() == data.as_slice() {
                return found;
            }
        }
        let photo = Arc::new(Photo {
            profile: p.into(),
            data: data.into_boxed_slice(),
            budget: self.bytes.clone(),
        });
        self.bytes.fetch_add(photo.cost(), Ordering::Relaxed);
        self.cache.insert(key, Arc::downgrade(&photo));
        photo
    }
    fn collect(&mut self) {
        self.cache.retain(|_, v| v.strong_count() > 0);
    }
    fn extract(&mut self, p: &str, scene: &mut V) -> Vec<(usize, Arc<Photo>)> {
        let mut photos = Vec::new();
        for (i, block) in scene["blocks"]
            .as_array_mut()
            .unwrap()
            .iter_mut()
            .enumerate()
        {
            if let Some(data) = block
                .get("img")
                .and_then(V::as_str)
                .and_then(|s| s.strip_prefix(JPEG))
                .and_then(|s| STANDARD.decode(s).ok())
            {
                photos.push((i, self.intern(p, data)));
                block.as_object_mut().unwrap().remove("img");
            }
        }
        photos
    }
}

use std::{
    collections::{HashMap, HashSet, VecDeque},
    io::{Read, Write},
};

struct Frame {
    id: u64,
    profile: String,
    tab: String,
    site: String,
    at: u64,
    expires: u64,
    background: bool,
    closed: bool,
    emptied: bool,
    compact: bool,
    bytes: Vec<u8>,
    photos: Vec<(usize, Arc<Photo>)>,
    search: SearchIndex,
    links: Box<[LinkRef]>,
}

// Each link points into the compressed scene. Do not store a second set of
// URLs, query parameters or thumbnails. Keys only determine visibility,
// never authorization. Opening verifies the exact URL against the scene.
struct LinkRef {
    key: u64,
    block: usize,
}
fn link_refs(scene: &V) -> Box<[LinkRef]> {
    let mut seen = HashMap::<&str, usize>::new();
    let mut refs = Vec::<LinkRef>::new();
    for (i, b) in scene["blocks"].as_array().into_iter().flatten().enumerate() {
        let Some(url) = b["url"]
            .as_str()
            .filter(|u| !u.is_empty() && u.len() <= 4096)
        else {
            continue;
        };
        if let Some(&idx) = seen.get(url) {
            let old = &scene["blocks"][refs[idx].block];
            // Prefer the headline over a decorative image with the same target.
            let rank = |b: &V| {
                (
                    b.get("fit").is_none(),
                    b["size"].as_f64().unwrap_or(0.0) as u32,
                    b["label"].as_str().unwrap_or("").len().min(120),
                )
            };
            if rank(b) > rank(old) && b["label"].as_str().is_some_and(|s| !s.is_empty()) {
                refs[idx].block = i;
            }
            continue;
        }
        let mut hash = DefaultHasher::new();
        url.hash(&mut hash);
        seen.insert(url, refs.len());
        refs.push(LinkRef {
            key: hash.finish(),
            block: i,
        });
    }
    refs.into_boxed_slice()
}

// Bound this per-frame index and drop it with the frame. Never index image bytes or query parameters.
fn fold(s: &str) -> String {
    s.chars()
        .flat_map(char::to_lowercase)
        .filter_map(|c| {
            Some(match c {
                'á' | 'à' | 'ã' | 'â' | 'ä' => 'a',
                'é' | 'ê' | 'è' | 'ë' => 'e',
                'í' | 'ì' | 'î' | 'ï' => 'i',
                'ó' | 'ò' | 'ô' | 'õ' | 'ö' => 'o',
                'ú' | 'ù' | 'û' | 'ü' => 'u',
                'ç' => 'c',
                '\u{0300}'..='\u{036f}' => return None,
                _ => c,
            })
        })
        .collect()
}
const INDEX_BYTES: usize = 16_384;
type TailFilter = [u64; 128];

struct SearchIndex {
    text: Box<str>,
    tail: Option<Box<TailFilter>>,
}

// Reserve 1 KiB of a long frame's index for a set of three-byte substrings.
// Absence rules out a match. Collisions only cause a metadata check.
fn triples(bytes: &[u8]) -> impl Iterator<Item = (usize, u64)> + '_ {
    bytes.windows(3).map(|b| {
        let key = u32::from_le_bytes([b[0], b[1], b[2], 0]);
        let bit = (key.wrapping_mul(0x9e37_79b1) >> 19) as usize;
        (bit / 64, 1u64 << (bit % 64))
    })
}

fn searchable_path(url: &str) -> impl Iterator<Item = char> + '_ {
    url.split(['?', '#']).next().unwrap_or("").chars().take(240)
}

fn search_text(site: &str, scene: &V) -> String {
    let mut text = String::from(site);
    for b in scene["blocks"].as_array().into_iter().flatten() {
        if let Some(label) = b["label"].as_str() {
            text.push('\n');
            text.extend(label.chars().take(360));
        }
        if let Some(link) = b["url"].as_str() {
            text.push('\n');
            text.extend(searchable_path(link));
        }
    }
    fold(&text)
}

fn index(site: &str, scene: &V) -> SearchIndex {
    let mut text = search_text(site, scene);
    let tail = if text.len() > INDEX_BYTES {
        let cut = text.floor_char_boundary(INDEX_BYTES - std::mem::size_of::<TailFilter>());
        let mut bits = Box::new([0u64; 128]);
        // Cover terms crossing the cut, including a multibyte character.
        // Filter the complete text so long terms spanning both halves work.
        for (i, mask) in triples(text.as_bytes()) {
            bits[i] |= mask;
        }
        text.truncate(cut);
        Some(bits)
    } else {
        None
    };
    SearchIndex {
        text: text.into_boxed_str(),
        tail,
    }
}

impl SearchIndex {
    fn usage(&self) -> usize {
        self.text.len() + self.tail.as_deref().map_or(0, std::mem::size_of_val)
    }
    fn possible(&self, terms: &[&str]) -> bool {
        if let Some(bits) = &self.tail {
            return terms
                .iter()
                .all(|term| triples(term.as_bytes()).all(|(i, mask)| bits[i] & mask != 0));
        }
        terms.iter().all(|term| self.text.contains(term))
    }
}
impl Frame {
    fn matches(&self, terms: &[&str]) -> bool {
        if !self.search.possible(terms) {
            return false;
        }
        if self.search.tail.is_none() || terms.iter().all(|t| self.search.text.contains(t)) {
            return true;
        }
        self.metadata().is_some_and(|scene| {
            let text = search_text(&self.site, &scene);
            terms.iter().all(|t| text.contains(t))
        })
    }

    fn usage(&self) -> usize {
        self.bytes.capacity()
            + self.search.usage()
            + std::mem::size_of_val(self.links.as_ref())
            + self.profile.len()
            + self.tab.len()
            + self.site.len()
            + self.photos.capacity() * std::mem::size_of::<(usize, Arc<Photo>)>()
            + 264
    }

    fn metadata(&self) -> Option<V> {
        let mut b = Vec::new();
        ZlibDecoder::new(self.bytes.as_slice())
            .take(2_000_000)
            .read_to_end(&mut b)
            .ok()?;
        serde_json::from_slice(&b).ok()
    }

    fn decode(&self) -> Option<V> {
        let mut scene = self.metadata()?;
        for (i, img) in &self.photos {
            scene["blocks"][*i]["img"] = V::String(format!("{JPEG}{}", STANDARD.encode(&img.data)))
        }
        Some(scene)
    }
    fn reduce(&mut self, pool: &mut Pool) {
        // Re-encoding a shared photo would allocate another copy without releasing the original.
        self.compact = true;
        for (_, img) in &mut self.photos {
            if Arc::strong_count(img) > 1 {
                self.compact = false;
                continue;
            }
            if let Some(small) = shrink(&img.data) {
                if small.len() < img.data.len() {
                    *img = pool.intern(&self.profile, small);
                }
            }
        }
    }
}
fn shrink(b: &[u8]) -> Option<Vec<u8>> {
    let reader = || ImageReader::with_format(Cursor::new(b), image::ImageFormat::Jpeg);
    let (w, h) = reader().into_dimensions().ok()?;
    if w > 1024 || h > 1024 || w.max(h) <= 96 {
        return None;
    }
    let im = reader().decode().ok()?.thumbnail(96, 96).to_rgb8();
    let mut out = vec![];
    JpegEncoder::new_with_quality(&mut out, 52)
        .encode_image(&im)
        .ok()?;
    Some(out)
}
fn pack(v: &V) -> Option<Vec<u8>> {
    let mut enc = ZlibEncoder::new(Vec::new(), Compression::fast());
    enc.write_all(&serde_json::to_vec(v).ok()?).ok()?;
    enc.finish().ok()
}
fn valid_site(s: &str) -> bool {
    url::Url::parse(s).is_ok_and(|u| {
        matches!(u.scheme(), "http" | "https") && u.origin().ascii_serialization() == s
    })
}
#[derive(Clone)]
struct Policy {
    seconds: u64,
    quality: String,
    mode: String,
}
impl Default for Policy {
    fn default() -> Self {
        Self {
            seconds: 120,
            quality: "balanced".into(),
            mode: "auto".into(),
        }
    }
}
pub struct History {
    frames: VecDeque<Frame>,
    pool: Pool,
    serial: u64,
    cap: usize,
    policies: HashMap<String, Policy>,
}
impl Default for History {
    fn default() -> Self {
        Self {
            frames: VecDeque::new(),
            pool: Pool::default(),
            serial: 0,
            cap: 128 << 20,
            policies: HashMap::new(),
        }
    }
}
impl History {
    fn usage(&self) -> usize {
        self.frames.iter().map(|f| f.usage()).sum::<usize>() + self.pool.usage()
    }
    pub fn sweep(&mut self, now: u64) {
        let len = self.frames.len();
        self.frames.retain(|f| f.at <= now && f.expires > now);
        if self.frames.len() != len {
            self.pool.collect()
        }
    }
    pub fn keep_alive(&self) -> bool {
        !self.frames.is_empty() || self.policies.values().any(|p| p.mode == "resident")
    }
    pub fn disconnect(&mut self, p: &str) {
        if self.policies.get(p).is_some_and(|v| v.mode == "strict") {
            self.frames.retain(|f| f.profile != p);
            self.pool.collect()
        }
        for f in self.frames.iter_mut().filter(|f| f.profile == p) {
            f.closed = true
        }
    }
    fn fit(&mut self) {
        let mut used = self.usage() - self.pool.usage();
        if used + self.pool.usage() <= self.cap * 9 / 10 && self.frames.len() <= 2048 {
            return;
        }
        if used + self.pool.usage() > self.cap * 9 / 10 {
            for f in &mut self.frames {
                if used + self.pool.usage() <= self.cap * 8 / 10 {
                    break;
                }
                if !f.compact
                    && self
                        .policies
                        .get(&f.profile)
                        .is_some_and(|p| p.quality == "balanced")
                {
                    f.reduce(&mut self.pool);
                }
            }
        }
        while used + self.pool.usage() > self.cap || self.frames.len() > 2048 {
            let Some(f) = self.frames.pop_front() else {
                break;
            };
            used = used.saturating_sub(f.usage());
        }
        self.pool.collect();
    }
    // Walk from newest to oldest within each tab. Seen destinations from
    // the newest open frame can never be reported as missing, even when a
    // search would filter that frame out. Closed tabs have no visible links.
    fn missing(&self, profile: &str, tab: &str, query: &str) -> V {
        const LIMIT: usize = 80;
        let query = fold(&query.chars().take(96).collect::<String>());
        let terms: Vec<_> = query.split_whitespace().take(12).collect();
        let mut tabs = HashSet::new();
        let mut seen = HashSet::new();
        let mut results = Vec::new();
        for f in self
            .frames
            .iter()
            .rev()
            .filter(|f| f.profile == profile && (tab.is_empty() || tab == f.tab))
        {
            let live = tabs.insert(f.tab.as_str()) && !f.closed && !f.emptied;
            // Decompress at most once, and only for a previously unseen missing link.
            let possible = f.search.possible(&terms);
            let mut scene = None;
            for link in &f.links {
                let key = (f.tab.as_str(), link.key);
                if live {
                    seen.insert(key);
                    continue;
                }
                // For a query, retain the most recent matching headline. A
                // more recent nonmatching alias must not hide an older match.
                if !possible || seen.contains(&key) {
                    continue;
                }
                if scene.is_none() {
                    scene = f.metadata()
                }
                let Some(meta) = &scene else { break };
                let block = &meta["blocks"][link.block];
                let Some(url) = block["url"].as_str() else {
                    continue;
                };
                let full_label = block["label"].as_str().unwrap_or("");
                if !terms.is_empty() {
                    let path: String = searchable_path(url).collect();
                    let searchable = fold(&format!("{} {} {}", f.site, full_label, path));
                    if !terms.iter().all(|term| searchable.contains(term)) {
                        continue;
                    }
                }
                seen.insert(key);
                let label: String = full_label.chars().take(180).collect();
                if results.len() == LIMIT {
                    return json!({"items":results,"more":true});
                }
                results.push(
                    json!({"id":f.id,"site":f.site,"at":f.at,"expires":f.expires,
                  "closed":f.closed,"tab":f.tab,"url":url,"label":label}),
                );
            }
        }
        json!({"items":results,"more":false})
    }

    pub fn request(&mut self, p: &str, m: &V, now: u64) -> V {
        self.sweep(now);
        let s = |k: &str| m[k].as_str().unwrap_or("");
        let tab = s("tab");
        let site = s("site");
        let bad = json!({"error":"invalid"});
        match s("op") {
            "settings" => {
                if !matches!(s("mode"), "resident" | "strict" | "auto")
                    || !matches!(s("quality"), "fast" | "balanced" | "max")
                {
                    return bad;
                }
                let seconds = m["seconds"].as_u64().unwrap_or(120).clamp(10, 900);
                self.cap = (m["mb"].as_u64().unwrap_or(128).clamp(8, 1024) as usize) << 20;
                self.policies.insert(
                    p.to_owned(),
                    Policy {
                        seconds,
                        quality: s("quality").into(),
                        mode: s("mode").into(),
                    },
                );
                for f in self.frames.iter_mut().filter(|f| f.profile == p) {
                    f.expires = f.expires.min(f.at + seconds * 1000)
                }
                self.sweep(now);
                self.fit()
            }
            "put" => {
                let scene = &m["scene"];
                if !valid_site(site)
                    || tab.is_empty()
                    || tab.len() > 100
                    || site.len() > 512
                    || !scene["blocks"].as_array().is_some_and(|v| v.len() <= 480)
                {
                    return bad;
                }
                let Some(at) = m["at"].as_u64() else {
                    return bad;
                };
                let policy = self.policies.entry(p.into()).or_default();
                if at > now + 1000 || now.saturating_sub(at) >= policy.seconds * 1000 {
                    return bad;
                }
                let mut stripped = scene.clone();
                let photos = self.pool.extract(p, &mut stripped);
                let Some(bytes) = pack(&stripped) else {
                    return bad;
                };
                // Suppress immediate same-tab repeats without extending retention or skipping a change back.
                if self
                    .frames
                    .iter()
                    .rev()
                    .find(|f| f.profile == p && f.tab == tab)
                    .is_some_and(|f| {
                        !f.closed
                            && !f.emptied
                            && f.site == site
                            && at.saturating_sub(f.at) < 1200
                            && f.bytes == bytes
                            && f.photos.len() == photos.len()
                            && f.photos
                                .iter()
                                .zip(&photos)
                                .all(|((i, a), (j, b))| i == j && Arc::ptr_eq(a, b))
                    })
                {
                    return json!({"ok":true,"duplicate":true});
                }
                self.serial += 1;
                self.frames.push_back(Frame {
                    id: self.serial,
                    profile: p.into(),
                    site: site.into(),
                    tab: tab.into(),
                    at: at.min(now),
                    expires: at.min(now) + policy.seconds * 1000,
                    background: m["background"] == true,
                    closed: false,
                    emptied: false,
                    compact: policy.quality == "fast",
                    bytes,
                    photos,
                    search: index(site, scene),
                    links: link_refs(scene),
                });
                self.fit()
            }
            "empty" => {
                let Some(at) = m["at"].as_u64() else {
                    return bad;
                };
                let latest = self
                    .frames
                    .iter_mut()
                    .rev()
                    .find(|f| f.profile == p && f.tab == tab && !f.closed);
                if let Some(frame) = latest {
                    if at < frame.at || at > now + 1000 {
                        return bad;
                    }
                    frame.emptied = true;
                    return json!({"ok":true,"history":true});
                }
                return json!({"ok":true,"history":false});
            }
            "close" => {
                for f in self
                    .frames
                    .iter_mut()
                    .filter(|f| f.profile == p && f.tab == tab)
                {
                    f.closed = true
                }
            }
            "clear" => {
                self.frames
                    .retain(|f| f.profile != p || (!site.is_empty() && f.site != site));
                self.pool.collect();
            }
            "list" => {
                let query = fold(&s("query").chars().take(96).collect::<String>());
                let terms: Vec<_> = query.split_whitespace().take(12).collect();
                let items:Vec<_>=self.frames.iter().rev()
                    .filter(|f|f.profile==p && (tab.is_empty()||f.tab==tab))
                    .filter(|f|f.matches(&terms))
                    .map(|f|json!({"id":f.id,"tab":f.tab,"at":f.at,"site":f.site,"expires":f.expires,"closed":f.closed,"background":f.background,"emptied":f.emptied})).collect();
                return json!({"items":items,"used":self.usage(),"cap":self.cap,"searchable":true});
            }
            "missing" => return self.missing(p, tab, s("query")),
            "seek" | "verify" => {
                let Some(f) = self
                    .frames
                    .iter()
                    .find(|f| f.profile == p && m["id"] == f.id)
                else {
                    return json!({"error":"expired"});
                };
                if s("op") == "verify" {
                    let url = s("url");
                    if url.is_empty()
                        || !f.metadata().is_some_and(|v| {
                            v["blocks"]
                                .as_array()
                                .is_some_and(|blocks| blocks.iter().any(|b| b["url"] == url))
                        })
                    {
                        return bad;
                    }
                    return json!({"ok":true,"expires":f.expires,"site":f.site,"tab":f.tab});
                }
                return json!({"scene":f.decode(),"expires":f.expires,"site":f.site,"tab":f.tab});
            }
            "hello" => {
                return json!({"version":1,"missing":true,"verify":true,"release":env!("CARGO_PKG_VERSION")})
            }
            _ => return bad,
        }
        json!({"ok":true})
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn frame() -> V {
        json!({"op":"put","at":1000,"site":"https://example.org","tab":"t","scene":{"blocks":[{"text":"rockets"}]}})
    }
    #[test]
    fn adaptive_reduces_old_images_only() {
        let img = image::RgbImage::from_fn(300, 200, |x, y| {
            image::Rgb([(x * y) as u8, x as u8, y as u8])
        });
        let mut jpeg = vec![];
        JpegEncoder::new_with_quality(&mut jpeg, 90)
            .encode_image(&img)
            .unwrap();
        let uri = format!("data:image/jpeg;base64,{}", STANDARD.encode(jpeg));
        let mut v = frame();
        v["scene"]["blocks"][0]["img"] = json!(uri);
        for quality in ["balanced", "max", "fast"] {
            let mut h = History::default();
            h.request(
                "a",
                &json!({"op":"settings","mode":"auto","quality":quality}),
                1000,
            );
            h.request("a", &v, 1000);
            h.cap = h.usage() + 1;
            h.fit();
            let block = &h.frames.front().unwrap().decode().unwrap()["blocks"][0];
            assert_eq!(block["text"], "rockets");
            assert_eq!(
                block["img"].as_str().unwrap().len() < uri.len(),
                quality == "balanced"
            )
        }
    }
    #[test]
    fn expiry_and_isolation() {
        let mut h = History::default();
        h.request("a", &frame(), 1000);
        h.request("a", &json!({"op":"close","tab":"t"}), 41000);
        let get = json!({"op":"seek","id":1});
        assert!(h.request("b", &get, 42000)["scene"].is_null());
        assert_eq!(h.request("a", &get, 120999)["scene"], frame()["scene"]);
        assert_eq!(h.request("a", &get, 121000)["error"], "expired");
    }
    #[test]
    fn modes_and_purge() {
        let mut h = History::default();
        h.request(
            "a",
            &json!({"op":"settings","quality":"max","mode":"strict"}),
            1000,
        );
        for p in ["a", "b"] {
            h.request(p, &frame(), 1000);
        }
        h.disconnect("a");
        assert_eq!(h.frames.len(), 1);
        h.disconnect("b");
        assert!(h.keep_alive());
        h.request(
            "b",
            &json!({"op":"clear","site":"https://example.org"}),
            1200,
        );
        assert!(!h.keep_alive())
    }
    #[test]
    fn pressure() {
        let mut h = History {
            cap: 1100,
            ..History::default()
        };
        for i in 0..20 {
            let mut v = frame();
            v["scene"]["blocks"][0]["text"] = json!(i);
            h.request("a", &v, 1000);
        }
        assert!(h.usage() <= 1100);
        assert_eq!(h.frames.back().unwrap().id, 20)
    }
    #[test]
    fn shared_images_are_released_with_last_frame() {
        let mut h = History::default();
        let mut a = frame();
        a["scene"]["blocks"][0]["img"] = json!(format!("{JPEG}{}", STANDARD.encode([9; 8192])));
        h.request("p", &a, 1000);
        assert_eq!(h.request("p", &a, 1050)["duplicate"], true);
        let one = h.pool.usage();
        assert!(one > 8192);
        let mut b = a.clone();
        b["tab"] = json!("q");
        b["at"] = json!(2000);
        b["scene"]["blocks"][0]["url"] = json!("https://example.org/2");
        h.request("p", &b, 2000);
        assert_eq!(h.pool.usage(), one);
        h.request("q", &b, 2000);
        assert_eq!(h.pool.usage(), 2 * one);
        h.request("q", &json!({"op":"clear"}), 3000);
        h.sweep(121000);
        assert_eq!(h.pool.usage(), one);
        assert_eq!(
            h.request("p", &json!({"op":"seek","id":2}), 121100)["scene"],
            b["scene"]
        );
        h.sweep(122000);
        assert_eq!(h.pool.usage(), 0);
        assert!(h.pool.cache.is_empty());
    }
    #[test]
    fn increasing_never_renews() {
        let mut h = History::default();
        h.request("a", &frame(), 1000);
        for seconds in [30, 120] {
            h.request(
                "a",
                &json!({"op":"settings","mode":"auto","quality":"balanced","seconds":seconds}),
                1000,
            );
        }
        h.sweep(31000);
        assert!(h.frames.is_empty())
    }
}

#[cfg(test)]
mod search_tests {
    use super::*;
    #[test]
    fn query_respects_privacy_scope_and_lifetime() {
        let mut h = History::default();
        let frame = json!({"op":"put","at":1000,"site":"https://example.org","tab":"t","scene":{"blocks":[{"label":"Marés e ação","url":"https://foo.org/ondas?q=oculto#segredo","img":"hidden"}]}});
        h.request("p", &frame, 1000);
        h.request("p", &json!({"op":"close","tab":"t"}), 2000);
        let query = json!({"op":"list","query":"ACAO mares ONDAS"});
        assert_eq!(h.request("p", &query, 3000)["items"][0]["closed"], true);
        for word in ["hidden", "oculto", "segredo"] {
            assert_eq!(
                h.request("p", &json!({"op":"list","query":word}), 3000)["items"],
                json!([])
            );
        }
        assert_eq!(h.request("q", &query, 3000)["items"], json!([]));
        assert_eq!(
            h.request(
                "p",
                &json!({"op":"list","query":"mares","tab":"other"}),
                3000
            )["items"],
            json!([])
        );
        assert_eq!(h.request("p", &query, 121000)["items"], json!([]));
    }
    #[test]
    fn index_bounds_are_utf8_safe() {
        let scene = json!({"blocks":vec![json!({"label":"中".repeat(360)});400]});
        let search = index("https://example.org", &scene);
        assert!(search.tail.is_some());
        assert!(search.usage() <= INDEX_BYTES);
    }
}

#[cfg(test)]
mod missing_tests {
    use super::*;

    fn put(h: &mut History, p: &str, t: &str, at: u64, blocks: V) {
        let v = json!({"op":"put","tab":t,"site":"https://example.org","at":at,"scene":{"blocks":blocks}});
        assert_eq!(h.request(p, &v, at)["ok"], true);
    }

    #[test]
    fn links_disappear_and_reappear() {
        let mut h = History::default();
        let one = json!({"url":"https://example.org/1?name=hidden","label":"Marés do Sul"});
        let two = json!({"url":"https://example.org/2","label":"News"});
        let request = json!({"op":"missing"});
        put(
            &mut h,
            "p",
            "t",
            1000,
            json!([{"url":one["url"],"fit":"cover","label":"Image"},{"url":one["url"],"label":"News"},one,two]),
        );
        assert_eq!(h.request("p", &request, 1000)["items"], json!([]));
        put(&mut h, "p", "t", 1100, json!([two]));
        let result = h.request("p", &request, 1101);
        assert_eq!(result["items"].as_array().unwrap().len(), 1);
        assert_eq!(result["items"][0]["label"], one["label"]);
        assert_eq!(result["items"][0]["id"], 1);
        assert_eq!(
            h.request("p", &json!({"op":"missing","query":"mares sul"}), 1102),
            result
        );
        assert_eq!(
            h.request("p", &json!({"op":"missing","query":"hidden"}), 1102)["items"],
            json!([])
        );
        assert_eq!(h.request("q", &request, 1102)["items"], json!([]));
        assert_eq!(
            h.request("p", &json!({"op":"missing","tab":"other"}), 1102)["items"],
            json!([])
        );
        put(&mut h, "p", "t", 1200, json!([one, two]));
        assert_eq!(h.request("p", &request, 1200)["items"], json!([]));
        h.request("p", &json!({"op":"close","tab":"t"}), 1201);
        let closed = h.request("p", &request, 1202);
        assert_eq!(closed["items"].as_array().unwrap().len(), 2);
        assert_eq!(closed["items"][0]["closed"], true);
        assert_eq!(h.request("p", &request, 121200)["items"], json!([]));
    }

    #[test]
    fn off_screen_search_finds_headlines_past_the_index_limit() {
        let mut h = History::default();
        let mut blocks = vec![json!({"label":"x".repeat(360)}); 50];
        let url = "https://example.org/article?ref=unlisted";
        blocks.push(json!({"url":url, "label":"Aurora boreal"}));
        put(&mut h, "p", "t", 1000, json!(blocks));
        put(&mut h, "p", "t", 1100, json!([{"label":"Next page"}]));
        let find = |query: &str| json!({"op":"missing", "query":query});
        assert_eq!(h.request("p", &find(""), 1101)["items"][0]["url"], url);
        assert_eq!(
            h.request("p", &find("aurora"), 1101)["items"][0]["url"],
            url
        );
        assert_eq!(h.request("p", &find("unlisted"), 1101)["items"], json!([]));
        for (term, count) in [
            ("aurora", 1),
            ("unlisted", 0),
            ("aurora example", 1),
            ("au", 1),
        ] {
            let list = h.request("p", &json!({"op":"list","query":term}), 1101);
            assert_eq!(list["items"].as_array().unwrap().len(), count);
        }
    }

    #[test]
    fn empty_is_scoped_idempotent_and_does_not_create_a_preview() {
        let mut h = History::default();
        let block = json!([{"label":"Story","url":"https://example.org/story"}]);
        let empty = json!({"op":"empty","tab":"t","at":1100});
        let missing = json!({"op":"missing"});
        put(&mut h, "p", "t", 1000, block.clone());
        assert_eq!(h.request("q", &empty, 1100)["history"], false);
        assert_eq!(h.request("p", &missing, 1100)["items"], json!([]));
        for _ in 0..2 {
            assert_eq!(h.request("p", &empty, 1100)["history"], true);
        }
        assert_eq!(h.frames.len(), 1);
        assert_eq!(h.request("p", &missing, 1100)["items"][0]["closed"], false);
        put(&mut h, "p", "t", 1200, block);
        assert_eq!(h.request("p", &empty, 1201)["error"], "invalid");
        assert_eq!(h.request("p", &missing, 1201)["items"], json!([]));
        h.request("p", &json!({"op":"close","tab":"t"}), 1202);
        assert_eq!(h.request("p", &missing, 1203)["items"][0]["closed"], true);
    }

    #[test]
    fn full_headlines_and_older_aliases_remain_searchable() {
        let mut h = History::default();
        let url = "https://example.org/1?ref=unlisted";
        let headline = "texto ".repeat(32) + "oceano";
        put(
            &mut h,
            "p",
            "t",
            1000,
            json!([{"url":url,"label":headline}]),
        );
        put(&mut h, "p", "t", 1100, json!([{"url":url,"label":"New"}]));
        let query = json!({"op":"missing","query":"oceano"});
        assert_eq!(h.request("p", &query, 1101)["items"], json!([]));
        put(&mut h, "p", "t", 1200, json!([{"label":"Other"}]));
        let found = h.request("p", &query, 1201);
        assert_eq!(found["items"][0]["id"], 1);
        assert_eq!(
            found["items"][0]["label"].as_str().unwrap().chars().count(),
            180
        );
        assert_eq!(
            h.request("p", &json!({"op":"missing"}), 1201)["items"][0]["id"],
            2
        );
    }

    #[test]
    fn verify_requires_exact_live_destination() {
        let mut h = History::default();
        put(
            &mut h,
            "p",
            "t",
            1000,
            json!([{"url":"https://example.org/a"}]),
        );
        let check = json!({"op":"verify","id":1,"url":"https://example.org/a"});
        assert_eq!(h.request("p", &check, 1100)["ok"], true);
        assert!(h.request("q", &check, 1100)["ok"].is_null());
        assert!(h.request(
            "p",
            &json!({"op":"verify","id":1,"url":"https://example.org/a#fragment"}),
            1100
        )["ok"]
            .is_null());
        h.request("p", &json!({"op":"clear"}), 1100);
        assert_eq!(h.request("p", &check, 1101)["error"], "expired");
    }

    #[test]
    fn bounded_list_and_latest_snapshot_win() {
        let mut h = History::default();
        let cards: Vec<_> = (0..110)
            .map(|i| json!({"url":format!("https://example.org/{i}"),"label":"Old"}))
            .collect();
        put(&mut h, "p", "tab", 1000, json!(cards));
        put(
            &mut h,
            "p",
            "tab",
            1100,
            json!([{"url":"https://example.org/0","label":"Current"}]),
        );
        let result = h.request("p", &json!({"op":"missing","query":"old"}), 1100);
        assert_eq!(result["more"], true);
        assert_eq!(result["items"].as_array().unwrap().len(), 80);
        assert_eq!(result["items"][0]["url"], "https://example.org/1");
    }
}
