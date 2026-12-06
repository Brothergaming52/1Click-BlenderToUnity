# 1Click — Extras & Sample Scene

Built & verified on **Blender 5.1.2** and **Unity 6000.3.20f1** (URP).

Contents of `Others/`:
- **`TextureTest.blend`** — Clean minimal test scene (`Sphere` with `Procedural Mud with water`, configured for the **Unity Only (Needed)** preset and root C# setup script).
- **`Exports/SphereMaterials/`** — Clean sample export generated from `TextureTest.blend`:
  - `SphereMaterialsSetup.cs` — Toggleable root C# script using Reflection to invoke `UnityTool` when installed (with standalone URP Lit fallback).
  - `Sphere/` — `Sphere.fbx`, baked PBR PNG textures (`Albedo`, `Normal`, `MetallicSmoothness`, `Occlusion`, `Height`), and `Procedural_Mud_with_water_manifest.json`.
