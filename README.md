# 1Click — Blender-to-Unity Material & Asset Pipeline

Automated material, procedural bake, Shader Graph, layered PBR, and multi-object package export pipeline from **Blender** to **Unity (URP)**.

---

## Built & Tested Versions

| Tool / Engine | Verified Version | Notes |
|---|---|---|
| **Blender** | **5.1.2** | Uses Cycles baking (`EMIT`, `NORMAL`, `AO`), FBX export, and Blender Python (`3.13`) |
| **Unity** | **6000.3.20f1** (Unity 6) | Package targets `6000.0+` with **Universal Render Pipeline (URP)** & `com.unity.shadergraph` |

---

## Repository Layout

1. **`BlenderTool/`** — Installable Blender add-on ([`unity_material_exporter.py`](BlenderTool/unity_material_exporter.py)).
   - Multi-object selection export into `<Output>/<PackageName>/<ObjectName>/`.
   - **Unity Only (Needed)** preset (omits `.mat` YAML templates, markdown guides, and redundant maps) vs **Full** preset.
   - Procedural node-group / Cycles map baking, packed MetallicSmoothness & RGBA MaskMaps, animated UV / flipbook / depth-intersection metadata, and toggleable Reflection-based root `<PackageName>Setup.cs` generation.
2. **`UnityTool/`** — Unity 6 Editor & Shader package (`Editor/`, `Shaders/`, `package.json`).
   - Imports multi-object packages (`Tools › 1Click › Material Importer` / `Alt+I`) or auto-wires drag-and-drop folders via `OneClickPostprocessor`.
   - Configures channel TextureImporters (`sRGB` / `Linear` / `NormalMap`), builds URP `Lit`, `Complex Lit`, `1Click/URP Layered Lit`, and editable Reflection-built `.shadergraph` assets, and assembles parented objects in the active scene.
   - See [`UnityTool/README.md`](UnityTool/README.md) for install and texture slot details.
3. **`Others/`** — Clean sample Blender scene ([`TextureTest.blend`](Others/TextureTest.blend)), verified example export (`Others/Exports/SphereMaterials/`), and [`Others/README.md`](Others/README.md).
