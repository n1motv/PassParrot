import os, shutil, pathlib, pytest

try:
    import PassParrot.paths as PP_paths
except Exception:
    PP_paths = None


@pytest.mark.skipif(PP_paths is None, reason="PassParrot.paths indisponible")
def test_write_portable_and_migrate(tmp_path):
    src = tmp_path / "src_data"; src.mkdir()
    (src / "vault1.aeg").write_bytes(b"dummy")
    dst = tmp_path / "dst_data"

    if hasattr(PP_paths, "write_portable_dir"):
        PP_paths.write_portable_dir(src)
    if hasattr(PP_paths, "write_portable_flag"):
        PP_paths.write_portable_flag(True)

    if hasattr(PP_paths, "migrate_storage"):
        PP_paths.migrate_storage(src, dst, overwrite=False)
        assert (dst / "vault1.aeg").exists()
