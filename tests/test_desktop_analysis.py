from desktop.analysis import FolderIndex, duplicate_groups, is_program_group, user_duplicates
from tests.paths import IS_WINDOWS, P


def _index():
    idx = FolderIndex(P("C:\\"))
    idx.add(P(r"C:\Users"), P("C:\\"), 1000, 10)
    idx.add(P(r"C:\Users\ana"), P(r"C:\Users"), 900, 9)
    idx.add(P(r"C:\Users\ana\proj"), P(r"C:\Users\ana"), 600, 6)
    idx.add(P(r"C:\Users\ana\proj\node_modules"), P(r"C:\Users\ana\proj"), 500, 5)
    idx.add(P(r"C:\Users\ana\proj\node_modules\x\node_modules"), P(r"C:\Users\ana\proj\node_modules\x"), 100, 1)
    idx.add(P(r"C:\Users\ana\proj\node_modules\x"), P(r"C:\Users\ana\proj\node_modules"), 200, 2)
    idx.add(P(r"C:\Users\ana\.git"), P(r"C:\Users\ana"), 50, 1)
    idx.add(P(r"C:\Games"), P("C:\\"), 3000, 3)
    return idx


def test_children_are_sorted_by_size():
    idx = _index()
    assert [c["name"] for c in idx.children(P("C:\\"))] == ["Games", "Users"]
    users = idx.children(P("C:\\"))[1]
    assert users["hasChildren"] is True
    if IS_WINDOWS:   # en Windows las rutas no distinguen mayúsculas
        assert idx.children(r"c:\users")[0]["name"] == "ana"
    assert idx.total(P("C:\\")) == (4000.0, 13)


def test_regenerable_skips_nested_and_ambiguous_names():
    found = idx_paths = [f["path"] for f in _index().regenerable()]
    assert idx_paths == [P(r"C:\Users\ana\proj\node_modules")]
    assert ".git" not in " ".join(found)


def test_forget_updates_ancestors_and_drops_subtree():
    idx = _index()
    idx.forget(P(r"C:\Users\ana\proj\node_modules"), 500, 5)
    assert idx.get(P(r"C:\Users\ana\proj\node_modules")) is None
    assert idx.get(P(r"C:\Users\ana\proj\node_modules\x")) is None
    assert idx.get(P(r"C:\Users\ana\proj"))["size"] == 100
    assert idx.get(P(r"C:\Users"))["size"] == 500
    assert idx.get(P(r"C:\Users\ana\proj"))["hasChildren"] is False
    # un archivo suelto también descuenta
    idx.forget(P(r"C:\Users\ana\video.mp4"), 40, 1)
    assert idx.get(P(r"C:\Users\ana"))["size"] == 360


def test_folder_nodes_filters_by_size():
    nodes = _index().folder_nodes(min_size=900)
    assert set(nodes) == {P(r"C:\Users"), P(r"C:\Users\ana"), P(r"C:\Games")}


def test_duplicate_groups_sorted_by_waste():
    groups = duplicate_groups({
        ("a.iso", 100): [P(r"C:\a.iso"), P(r"D:\a.iso")],
        ("b.mp4", 10): [P(r"C:\b.mp4"), P(r"C:\x\b.mp4"), P(r"C:\y\b.mp4")],
        ("solo.txt", 5): [P(r"C:\solo.txt")],
    })
    assert [(g["name"], g["waste"], g["count"]) for g in groups] == [("a.iso", 100.0, 2), ("b.mp4", 20.0, 3)]


def test_program_files_are_not_offered_as_duplicates():
    assert is_program_group("msedge.dll", [P(r"C:\a\msedge.dll"), P(r"C:\b\msedge.dll")])
    assert is_program_group("logo.png", [P(r"C:\Program Files\App\logo.png"), P(r"C:\Users\ana\logo.png")])
    assert is_program_group("x.png", [P(r"C:\Users\ana\proj\node_modules\x.png"), P(r"C:\Users\ana\x.png")])
    assert is_program_group("History", [P(r"C:\Users\ana\AppData\Local\Google\Chrome\History"), P(r"C:\Users\ana\AppData\Roaming\x\History")])
    assert not is_program_group("viaje.mp4", [P(r"C:\Users\ana\Videos\viaje.mp4"), P(r"D:\copia\viaje.mp4")])

    dups = {
        ("msedge.dll", 10): [P(r"C:\a\msedge.dll"), P(r"C:\b\msedge.dll")],
        ("viaje.mp4", 50): [P(r"C:\Users\ana\viaje.mp4"), P(r"D:\viaje.mp4")],
    }
    assert list(user_duplicates(dups)) == [("viaje.mp4", 50)]
    groups = {g["name"]: g["program"] for g in duplicate_groups(dups)}
    assert groups == {"viaje.mp4": False, "msedge.dll": True}
