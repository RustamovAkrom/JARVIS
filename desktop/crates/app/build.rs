//! The picture and the version that Windows shows for the program.

fn main() {
    println!("cargo:rerun-if-env-changed=JARVIS_VERSION");
    println!("cargo:rerun-if-env-changed=JARVIS_UPDATE_FOLDER");
    println!("cargo:rerun-if-changed=../../../config/jarvis.ico");
    #[cfg(windows)]
    {
        let mut about = winresource::WindowsResource::new();
        about
            .set_icon("../../../config/jarvis.ico")
            .set("ProductName", "JARVIS")
            .set("FileDescription", "JARVIS");
        if let Ok(version) = std::env::var("JARVIS_VERSION") {
            let mut number = 0;
            for part in version.split('.').chain(["0"; 4]).take(4) {
                number = number << 16 | part.parse::<u64>().unwrap_or(0);
            }
            about
                .set("ProductVersion", &version)
                .set("FileVersion", &version)
                .set_version_info(winresource::VersionInfo::FILEVERSION, number)
                .set_version_info(winresource::VersionInfo::PRODUCTVERSION, number);
        }
        about.compile().expect("the icon could not be added");
    }
}
