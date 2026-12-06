# 1Click Unity 6 Material Importer

A Unity 6 Editor tool that imports Blender-exported PBR textures, correctly configures every texture channel, builds a **URP Lit** material, and places the model in your scene — fully unpacked and ready to go.

---

## Install

**Method A — Copy into project (recommended)**
```
Copy UnityTool/ → YourProject/Assets/UnityTool/
```
Unity will auto-compile and show the tool under **Tools › 1Click › Material Importer**.

**Method B — Unity Package Manager (local)**
1. Open **Window › Package Manager**
2. Click **＋ → Add package from disk…**
3. Browse to `UnityTool/package.json`

---

## Workflow

### A — Manual (Editor Window)

1. In Blender, run **1Click Unity Material Exporter** (`BlenderTool/unity_material_exporter.py` in the N-panel → **1Click** tab)
2. In Unity, open **Tools › 1Click › Material Importer** (`Alt+I`)
3. Set **① Export Folder** to your package or object export folder (e.g. `Exports/<PackageName>`)
4. Click **Import All** (for multi-object packages) or pick a model file and click **Import & Setup**

That's it. The tool:
- Copies all textures + model into `Assets/1Click_Imports/<MaterialName>/`
- Sets `TextureImporter` settings per channel (sRGB / Linear / NormalMap)
- Creates a **URP Lit** material and wires every slot
- Instantiates the model in the active scene
- Fully unpacks the prefab
- Frames the object in the Scene view

### B — Auto (Drag & Drop)

If you drag an FBX directly into a folder that already contains textures named with 1Click conventions, **OneClickPostprocessor** runs automatically on import — no button press needed.

---

## Texture Slot Mapping

| Blender file | TextureImporter type | Unity Shader slot | sRGB? |
|---|---|---|---|
| `*_Albedo.*` | Default | `_BaseMap` | ✅ sRGB |
| `*_Normal.*` | **NormalMap** | `_BumpMap` | ❌ Linear |
| `*_MetallicSmoothness.png` | Default | `_MetallicGlossMap` | ❌ Linear |
| `*_CoatMap.png` | Default | `_ClearCoatMap` (`URP/Complex Lit`, R=CoatMask, G=CoatSmoothness) | ❌ Linear |
| `*_DetailNormal.*` | **NormalMap** | `_DetailNormalMap` (`_DETAIL_SCALED`) | ❌ Linear |
| `*_DetailAlbedo.*` | Default | `_DetailAlbedoMap` (`_DETAIL_SCALED`) | ✅ sRGB |
| `*_DetailMask.*` | Default | `_DetailMask` | ❌ Linear |
| `*_MaskMap.png` | Default | `_MaskMap` (`1Click/URP Layered Lit`) | ❌ Linear |
| `*_Mask_1..3.png` | Default | `_Mask1..3` (`1Click/URP Layered Lit`) | ❌ Linear |
| `*_Occlusion.*` | Default | `_OcclusionMap` | ❌ Linear |
| `*_Emission.*` | Default | `_EmissionMap` | ✅ sRGB |
| `*_Height.*` | Default | `_ParallaxMap` | ❌ Linear |
| `*_Specular.*` | Default | `_SpecGlossMap` | ✅ sRGB |
| `*_Opacity.*` | Default | Cutout / Transparent / Base alpha | ❌ Linear |

**MetallicSmoothness channel packing** (from Blender exporter):
```
R = Metallic    G = AO    B = 0    A = Smoothness (1 − Roughness)
```
Unity reads `_SmoothnessTextureChannel = 0` → alpha channel of `_MetallicGlossMap`.

**MaskMap channel packing** (Mask-Preserving layered export):
```
R = Mask 1    G = Mask 2    B = Mask 3    A = Opacity
```

---

## Files

| File | Purpose |
|---|---|
| `Editor/OneClickManifest.cs` | Shared JSON manifest DTO, suffix-first naming & Reflection helpers |
| `Editor/OneClickImporter.cs` | EditorWindow — the main UI & batch orchestrator |
| `Editor/TextureConfigurator.cs` | Sets TextureImporter flags per channel (suffix-first, up to 8K) |
| `Editor/MaterialBuilder.cs` | Builds / updates `URP Lit`, `URP Complex Lit`, and `1Click/URP Layered Lit` materials |
| `Editor/OneClickShaderGraphBuilder.cs` | Reflection-based `.shadergraph` generator (animated UVs, Triplanar, Mask Lerp) |
| `Editor/ScenePlacer.cs` | Instantiates model, unpacks prefab, assigns material(s) |
| `Editor/OneClickPostprocessor.cs` | Auto-wires on drag-and-drop import |
| `Shaders/OneClickLayeredLit.shader` | Generalized 1–4 layer URP Lit shader (Layered & Orthogonal masks, HeightLerp, Triplanar, Slope, Vertex Color) |
| `package.json` | Unity Package Manifest (Unity 6+) |

---

## Requirements & Tested Versions

- **Unity 6** (`6000.0+`, built & tested on **`6000.3.20f1`**)
- **Blender `5.1.2`** (`BlenderTool/unity_material_exporter.py`)
- **Universal Render Pipeline (URP)** & Shader Graph packages installed
- Scripts must live inside a folder named `Editor/` (already done)

---

## Tips

- Run **Assets › Reimport** on the model if the auto-postprocessor didn't fire.
- **Unity Only (Needed)** preset in Blender skips `.mat` YAML templates and markdown guides, keeping only `.fbx`, needed Unity `.png` textures, and `*_manifest.json`.
- If you enable **Root C# Setup Script (.cs)** in Blender, `<PackageName>Setup.cs` uses Reflection to invoke `UnityTool` automatically when present (or falls back standalone when `UnityTool` is not installed).
