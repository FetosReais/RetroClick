//! Windows UI thread. The tray has no access to browsing data.
use std::{
    ptr::{null, null_mut},
    sync::mpsc,
    thread,
};
use windows_sys::{
    core::w,
    Win32::{
        Foundation::*,
        System::LibraryLoader::GetModuleHandleW,
        UI::{Shell::*, WindowsAndMessaging::*},
    },
};

const CALLBACK: u32 = WM_APP + 41;
fn icon_data(h: HWND) -> NOTIFYICONDATAW {
    NOTIFYICONDATAW {
        cbSize: std::mem::size_of::<NOTIFYICONDATAW>() as u32,
        hWnd: h,
        uID: 1,
        ..Default::default()
    }
}
pub fn remove(h: isize) {
    // SAFETY: NIM_DELETE takes a copy of the window and icon identifiers.
    unsafe {
        Shell_NotifyIconW(NIM_DELETE, &icon_data(h as HWND));
    }
}
unsafe extern "system" fn proc(h: HWND, msg: u32, wp: WPARAM, lp: LPARAM) -> LRESULT {
    if msg == CALLBACK && matches!(lp as u32, WM_RBUTTONUP | WM_LBUTTONUP) {
        let mut pt = POINT::default();
        GetCursorPos(&mut pt);
        let menu = CreatePopupMenu();
        if menu.is_null() {
            return 0;
        }
        AppendMenuW(
            menu,
            MF_STRING | MF_DISABLED,
            0,
            w!("RetroClick · histórico local"),
        );
        AppendMenuW(menu, MF_STRING, 1, w!("Sobre o RetroClick"));
        AppendMenuW(menu, MF_SEPARATOR, 0, null());
        AppendMenuW(menu, MF_STRING, 2, w!("Apagar memória e sair"));
        SetForegroundWindow(h);
        let selected = TrackPopupMenu(
            menu,
            TPM_RETURNCMD | TPM_NONOTIFY | TPM_RIGHTBUTTON,
            pt.x,
            pt.y,
            0,
            h,
            null(),
        );
        DestroyMenu(menu);
        if selected == 1 {
            MessageBoxW(h,w!("RetroClick 0.5 · prévia local\n\nPara pausar, rever links e configurar o histórico, abra a extensão no navegador."),w!("RetroClick"),MB_OK|MB_ICONINFORMATION);
        }
        if selected == 2 {
            remove(h as isize);
            std::process::exit(0);
        }
        return 0;
    }
    DefWindowProcW(h, msg, wp, lp)
}
pub fn start() -> Option<isize> {
    let (tx, rx) = mpsc::channel();
    // SAFETY: the hidden window, icon and message loop are owned by this thread.
    // Only the numeric HWND is passed to the cleanup routine.
    thread::spawn(move || unsafe {
        let class = w!("RetroClickTrayWindow");
        let module = GetModuleHandleW(null());
        let wc = WNDCLASSW {
            lpszClassName: class,
            hInstance: module,
            lpfnWndProc: Some(proc),
            ..Default::default()
        };
        if RegisterClassW(&wc) == 0 {
            return;
        }
        let h = CreateWindowExW(
            0,
            class,
            w!("RetroClick"),
            0,
            0,
            0,
            0,
            0,
            null_mut(),
            null_mut(),
            module,
            null(),
        );
        if h.is_null() {
            return;
        }
        let mut png = include_bytes!("../extension/ui/icon.png").to_vec();
        let mut data = icon_data(h);
        data.hIcon =
            CreateIconFromResourceEx(png.as_mut_ptr(), png.len() as u32, 1, 0x30000, 32, 32, 0);
        if data.hIcon.is_null() {
            data.hIcon = LoadIconW(null_mut(), IDI_APPLICATION)
        }
        data.uFlags = NIF_ICON | NIF_MESSAGE | NIF_TIP;
        data.uCallbackMessage = CALLBACK;
        for (dst, u) in data
            .szTip
            .iter_mut()
            .zip("RetroClick · Local".encode_utf16())
        {
            *dst = u
        }
        if Shell_NotifyIconW(NIM_ADD, &data) == 0 {
            return;
        }
        let _ = tx.send(h as isize);
        let mut m = MSG::default();
        while GetMessageW(&mut m, null_mut(), 0, 0) > 0 {
            TranslateMessage(&m);
            DispatchMessageW(&m);
        }
    });
    rx.recv_timeout(std::time::Duration::from_secs(2)).ok()
}
