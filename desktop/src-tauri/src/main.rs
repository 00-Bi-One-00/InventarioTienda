//! Ventana del punto de venta.
//!
//! Solo muestra las pantallas que sirve el programa de Python. Cerrar la ventana
//! no apaga ese programa: en la computadora principal sigue corriendo aparte, y
//! las demás cajas pueden seguir vendiendo.

// En Windows, sin ventana negra de consola.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::net::{TcpStream, ToSocketAddrs};
use std::path::PathBuf;
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};
use std::{env, fs, thread};

use tauri::{AppHandle, Manager, Url, WebviewWindow};

const PUERTO: u16 = 8765;

/// El programa que guarda los datos. Solo existe en la computadora principal.
fn servidor() -> Option<PathBuf> {
    let carpeta = env::current_exe().ok()?.parent()?.join("servidor");
    let nombre = if cfg!(windows) { "ControlTienda.exe" } else { "ControlTienda" };
    Some(carpeta.join(nombre)).filter(|ruta| ruta.is_file())
}

fn responde(anfitrion: &str, puerto: u16) -> bool {
    let Ok(direcciones) = (anfitrion, puerto).to_socket_addrs() else {
        return false;
    };
    direcciones
        .into_iter()
        .any(|d| TcpStream::connect_timeout(&d, Duration::from_secs(2)).is_ok())
}

/// Arranca el servidor suelto, para que siga vivo al cerrar esta ventana.
fn arrancar(ruta: &PathBuf) -> std::io::Result<()> {
    let mut orden = Command::new(ruta);
    orden.stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const DETACHED_PROCESS: u32 = 0x0000_0008;
        const CREATE_NEW_PROCESS_GROUP: u32 = 0x0000_0200;
        orden.creation_flags(DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP);
    }
    orden.spawn().map(|_| ())
}

/// Acepta "192.168.1.50", "192.168.1.50:8765" o "http://192.168.1.50:8765/".
fn interpretar(texto: &str) -> Option<Url> {
    let texto = texto.trim();
    let completa = if texto.contains("://") {
        texto.to_string()
    } else {
        format!("http://{texto}")
    };
    let mut url = Url::parse(&completa).ok()?;
    if url.scheme() != "http" || url.host_str().is_none() {
        return None;
    }
    if url.port().is_none() {
        url.set_port(Some(PUERTO)).ok()?;
    }
    url.set_path("/");
    url.set_query(None);
    url.set_fragment(None);
    Some(url)
}

fn archivo_direccion(app: &AppHandle) -> Option<PathBuf> {
    Some(app.path().app_config_dir().ok()?.join("servidor.txt"))
}

fn abrir(ventana: &WebviewWindow, url: Url) -> Result<(), String> {
    let anfitrion = url.host_str().unwrap_or_default().to_string();
    if !responde(&anfitrion, url.port().unwrap_or(PUERTO)) {
        return Err(format!(
            "No responde {anfitrion}. Revisa que la computadora principal esté encendida, \
             en la misma red y con el acceso por red activado."
        ));
    }
    ventana.navigate(url).map_err(|e| e.to_string())
}

/// Lo que la página de inicio pide saber: a dónde conectarse.
#[tauri::command]
async fn iniciar(app: AppHandle, ventana: WebviewWindow) -> Result<String, String> {
    if let Some(ruta) = servidor() {
        if !responde("127.0.0.1", PUERTO) {
            arrancar(&ruta).map_err(|e| format!("No se pudo arrancar el programa: {e}"))?;
            let limite = Instant::now() + Duration::from_secs(60);
            while !responde("127.0.0.1", PUERTO) {
                if Instant::now() > limite {
                    return Err("El programa tardó demasiado en arrancar.".into());
                }
                thread::sleep(Duration::from_millis(300));
            }
        }
        abrir(&ventana, interpretar("127.0.0.1").ok_or("Dirección no válida")?)?;
        return Ok(String::new());
    }
    // Caja adicional: se usa la dirección guardada, si la hay.
    let guardada = archivo_direccion(&app)
        .and_then(|a| fs::read_to_string(a).ok())
        .unwrap_or_default();
    if let Some(url) = interpretar(&guardada) {
        if abrir(&ventana, url).is_ok() {
            return Ok(String::new());
        }
    }
    Ok(guardada)
}

#[tauri::command]
async fn conectar(app: AppHandle, ventana: WebviewWindow, direccion: String) -> Result<(), String> {
    let url = interpretar(&direccion).ok_or("Escribe la dirección, por ejemplo 192.168.1.50")?;
    abrir(&ventana, url.clone())?;
    if let Some(archivo) = archivo_direccion(&app) {
        if let Some(carpeta) = archivo.parent() {
            let _ = fs::create_dir_all(carpeta);
        }
        fs::write(archivo, url.as_str()).map_err(|e| e.to_string())?;
    }
    Ok(())
}

fn main() {
    tauri::Builder::default()
        // Las páginas que llegan por la red no pueden llamar a estas funciones:
        // Tauri solo las permite a las que van dentro del ejecutable.
        .invoke_handler(tauri::generate_handler![iniciar, conectar])
        .run(tauri::generate_context!())
        .expect("no se pudo abrir la ventana");
}

#[cfg(test)]
mod pruebas {
    use super::interpretar;

    #[test]
    fn direcciones() {
        for escrita in ["192.168.1.50", " 192.168.1.50:8765 ", "http://192.168.1.50:8765/algo"] {
            assert_eq!(interpretar(escrita).unwrap().as_str(), "http://192.168.1.50:8765/");
        }
        assert!(interpretar("").is_none());
        assert!(interpretar("https://ejemplo.com").is_none());
        assert!(interpretar("file:///etc/passwd").is_none());
    }
}
