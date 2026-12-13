import json, pathlib

d = pathlib.Path(r"D:\User\78257\Desktop\model3\20261210")

def dump(name, md_limit=1200, code_limit=700):
    nb = json.loads((d / name).read_text(encoding="utf-8"))
    print("#" * 78)
    print("#", name)
    print("#" * 78)
    for i, c in enumerate(nb["cells"]):
        src = "".join(c.get("source", [])).strip()
        if not src:
            continue
        kind = c.get("cell_type")
        limit = md_limit if kind == "markdown" else code_limit
        body = src if len(src) <= limit else src[:limit] + " …(截断)"
        print(f"\n----- [{i:02d}] {kind} -----")
        print(body)

dump("RAG1.ipynb")
dump("RAG2.ipynb")
dump("RAG3.ipynb")