---
icon: lucide/file-text
---

# Paperless-ngx

**For**: Paperless-ngx from its Docker image, with its export folder (`/usr/src/paperless/export`) mounted from the host. Any database: the export does not depend on it.

Paperless-ngx exports itself: `document_exporter` writes every document, with a manifest of its tags, correspondents, users and settings, to the export folder. The task backs up that folder; the data and media folders are not needed.

**Task**:

```yaml
- name: Paperless
  dir_source: user@server:/srv/paperless/export/
  before_backup: >-
    docker exec paperless document_exporter ../export --delete --no-progress-bar --no-thumbnail
```

**Needs**: the SSH user may run `docker`, and can read the export folder, whose files belong to the user of `USERMAP_UID`.

**Restore** into a new install: copy the snapshot into the export folder of the new install, start it, and import:

```bash
docker exec paperless document_importer ../export --no-progress-bar
```

The import wants an install without documents; the users and their passwords come from the export.

**Check**: the export holds `manifest.json` and, per document, the original and the archived PDF.

## Notes

- The export is a folder of files instead of one archive (`--zip`), so a document that did not change is a hard link in the next snapshot instead of a copy.
- `--delete` removes documents from the export that were deleted in Paperless; a later export only writes what changed.
- Thumbnails are left out (`--no-thumbnail`): the import makes them again.
- The exporter does not write to a temporary name. When it fails halfway, the backup fails and the snapshots stay as they were; the next export completes the folder.

**Tested**: Paperless-ngx 3.6.2, 2026-12-20: backup, import into a new install, and a document that came back with its content and the same original.
