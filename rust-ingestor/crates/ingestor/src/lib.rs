#![allow(
    clippy::missing_errors_doc,
    clippy::missing_panics_doc,
    clippy::too_many_lines,
    clippy::struct_excessive_bools
)]

use std::fs::{self, File};
use std::io::Write;
use std::path::Path;

use anyhow::Context;
use uuid::Uuid;

pub mod adapter;
pub mod adapters;
pub mod catalog;
pub mod checkpoint;
pub mod dedup;
pub mod domain;
pub mod http;
pub mod metrics;
pub mod price_slices;
pub mod runner;
pub mod storage;

/// Atomically writes `contents` to `target` by creating parent directories,
/// writing to a sibling temporary file, syncing, and renaming into place.
pub(crate) fn atomic_write(target: &Path, contents: &[u8]) -> anyhow::Result<()> {
    let parent = target
        .parent()
        .context("target path must have a parent directory")?;
    fs::create_dir_all(parent)
        .with_context(|| format!("failed to create directory {}", parent.display()))?;

    let base_name = target
        .file_name()
        .and_then(|n| n.to_str())
        .unwrap_or("file");
    let mut end = base_name.len().min(200);
    while !base_name.is_char_boundary(end) {
        end -= 1;
    }
    let stem = &base_name[..end];
    let tmp_name = format!(".{stem}.tmp.{}", Uuid::new_v4());
    let tmp_path = parent.join(tmp_name);

    let write_res = (|| -> anyhow::Result<()> {
        let mut file = File::create(&tmp_path)
            .with_context(|| format!("failed to create temp file {}", tmp_path.display()))?;
        file.write_all(contents)?;
        file.sync_all()?;
        Ok(())
    })();

    if let Err(err) = write_res {
        let _ = fs::remove_file(&tmp_path);
        return Err(err);
    }

    fs::rename(&tmp_path, target).with_context(|| {
        let _ = fs::remove_file(&tmp_path);
        format!(
            "failed to rename temp file {} to {}",
            tmp_path.display(),
            target.display()
        )
    })?;

    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use tempfile::TempDir;

    #[test]
    fn atomic_write_succeeds_for_230_byte_target_filename() {
        let dir = TempDir::new().unwrap();
        let name = format!("{}.json", "x".repeat(225));
        assert_eq!(name.len(), 230);
        let target = dir.path().join(name);
        atomic_write(&target, b"{\"ok\":true}").unwrap();
        assert_eq!(fs::read(&target).unwrap(), b"{\"ok\":true}");
    }
}
