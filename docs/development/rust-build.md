# Rust Build Performance Notes

This document summarizes the repository's fast-linking defaults and optional local build acceleration settings.

## Bundled `rust-lld` Linker

The repo-root [.cargo/config.toml](../../.cargo/config.toml) configures Rust's bundled LLD linker:

- **`x86_64-pc-windows-msvc`**: sets `linker = "rust-lld.exe"` to use the toolchain's bundled LLD linker. MSVC build tools are still required for system import libraries.
- **`x86_64-unknown-linux-gnu`**: `-C linker-features=+lld` is still unstable on Rust 1.101.0 (requires `-Z unstable-options`), and `-C link-arg=-fuse-ld=lld` requires `lld` on the host. It is left commented out in `.cargo/config.toml` so CI runners without `lld`/`clang` do not fail; opt in locally with `RUSTFLAGS="-C link-arg=-fuse-ld=lld"` or in `~/.cargo/config.toml`.

## Optional `sccache` (Cold Builds)

`sccache` is **not** enabled unconditionally in `.cargo/config.toml` so uncached environments never fail to build. To opt in locally:

- **PowerShell:**
  ```powershell
  $env:RUSTC_WRAPPER = "sccache"
  ```
- **bash / zsh:**
  ```bash
  export RUSTC_WRAPPER=sccache
  ```
- Or configure it in your user-level `~/.cargo/config.toml`:
  ```toml
  [build]
  rustc-wrapper = "sccache"
  ```

## Fast Incremental Dev Settings

For faster local iteration during development, you can override the `dev` profile locally via environment variables (or in `~/.cargo/config.toml`):

```toml
[profile.dev]
debug = 0            # Faster compilation and linking when debug symbols aren't needed
incremental = true   # Reuse previous compilation results
codegen-units = 256  # Maximize parallel codegen across CPU cores
```
