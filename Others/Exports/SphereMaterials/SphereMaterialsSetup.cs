// Placed at the root of exported package 'SphereMaterials'.
// Automatically uses 1Click UnityTool via Reflection if installed, or runs standalone URP Lit setup.
#if UNITY_EDITOR
using System;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.SceneManagement;

public static class SphereMaterialsSetup
{
    const string PKG_DISPLAY_NAME = "SphereMaterials";
    const string SCRIPT_CLASS_NAME = "SphereMaterialsSetup";

    [Serializable]
    class FallbackManifest
    {
        public string material;
        public string @object;
        public string fbx;
        public string alpha_mode;
        public float smoothness = 0.5f;
        public float metallic = 0.0f;
        public float[] base_color;
        public bool needs_shader_graph;
        public float[] position;
        public float[] rotation_euler;
        public float[] scale;
        public string[] layers;
    }

    [MenuItem("Tools/1Click/Setup Packages/SphereMaterials")]
    public static void SetupFromToolsMenu()
    {
        string pkgFolder = FindPackageAssetsFolder();
        if (string.IsNullOrEmpty(pkgFolder))
        {
            EditorUtility.DisplayDialog("1Click Package Setup",
                "Could not locate 'SphereMaterials' inside Assets/. Move the exported package folder into Assets/ first.", "OK");
            return;
        }
        SetupPackage(pkgFolder);
    }

    [MenuItem("Assets/1Click / Setup Package (SphereMaterials)")]
    public static void SetupFromAssetsMenu()
    {
        string pkgFolder = ResolveSelectedOrScriptFolder();
        if (string.IsNullOrEmpty(pkgFolder))
        {
            EditorUtility.DisplayDialog("1Click Package Setup",
                "Select the 'SphereMaterials' folder or SphereMaterialsSetup.cs inside Assets/.", "OK");
            return;
        }
        SetupPackage(pkgFolder);
    }

    public static void SetupPackage(string pkgAssetsRel)
    {
        // 1. Prefer full UnityTool importer via Reflection when installed in this Unity project
        Type importerType = FindType("OneClick.OneClickImporter");
        if (importerType != null)
        {
            MethodInfo importPkg = importerType.GetMethod(
                "ImportPackage",
                BindingFlags.Public | BindingFlags.Static,
                null,
                new[] { typeof(string), typeof(string), typeof(bool), typeof(bool), typeof(bool), typeof(bool), typeof(bool) },
                null);
            if (importPkg != null)
            {
                importPkg.Invoke(null, new object[] { pkgAssetsRel, "Assets/1Click_Imports", true, true, true, true, true });
                return;
            }
        }

        // 2. Portable standalone fallback (no UnityTool installed)
        RunStandaloneFallback(pkgAssetsRel);
    }

    static Type FindType(string fullName)
    {
        var t = Type.GetType(fullName, false);
        if (t != null) return t;
        foreach (var asm in AppDomain.CurrentDomain.GetAssemblies())
        {
            t = asm.GetType(fullName, false);
            if (t != null) return t;
        }
        return null;
    }

    static string FindPackageAssetsFolder()
    {
        foreach (string guid in AssetDatabase.FindAssets(SCRIPT_CLASS_NAME + " t:MonoScript"))
        {
            string p = AssetDatabase.GUIDToAssetPath(guid);
            if (Path.GetFileNameWithoutExtension(p).Equals(SCRIPT_CLASS_NAME, StringComparison.OrdinalIgnoreCase))
                return Path.GetDirectoryName(p)?.Replace('\\', '/');
        }
        return null;
    }

    static string ResolveSelectedOrScriptFolder()
    {
        string byScript = FindPackageAssetsFolder();
        if (!string.IsNullOrEmpty(byScript)) return byScript;
        string sel = AssetDatabase.GetAssetPath(Selection.activeObject);
        if (!string.IsNullOrEmpty(sel))
            return Directory.Exists(sel) ? sel.Replace('\\', '/') : Path.GetDirectoryName(sel)?.Replace('\\', '/');
        return null;
    }

    static void RunStandaloneFallback(string pkgAssetsRel)
    {
        string pkgAbs = Path.GetFullPath(Path.Combine(Application.dataPath, "..", pkgAssetsRel));
        if (!Directory.Exists(pkgAbs)) { Debug.LogError("[1Click] Package folder missing: " + pkgAssetsRel); return; }

        var subDirs = new List<string>();
        foreach (string d in Directory.GetDirectories(pkgAbs))
        {
            string name = Path.GetFileName(d);
            if (name.StartsWith(".")) continue;
            if (Directory.GetFiles(d, "*_manifest.json").Length > 0 || Directory.GetFiles(d, "*.fbx").Length > 0)
                subDirs.Add(pkgAssetsRel.TrimEnd('/') + "/" + name);
        }
        if (subDirs.Count == 0 && (Directory.GetFiles(pkgAbs, "*_manifest.json").Length > 0 || Directory.GetFiles(pkgAbs, "*.fbx").Length > 0))
            subDirs.Add(pkgAssetsRel);

        Scene scene = SceneManager.GetActiveScene();
        GameObject rootGo = null;
        if (scene.isLoaded && subDirs.Count > 1)
        {
            rootGo = GameObject.Find(PKG_DISPLAY_NAME) ?? new GameObject(PKG_DISPLAY_NAME);
            Undo.RegisterCreatedObjectUndo(rootGo, "1Click Package Setup");
        }

        bool notedAdvanced = false;
        foreach (string folderRel in subDirs)
        {
            FallbackManifest man = LoadFallbackManifest(folderRel);
            if (man != null && (man.needs_shader_graph || (man.layers != null && man.layers.Length >= 2)) && !notedAdvanced)
            {
                notedAdvanced = true;
                Debug.Log("[1Click] Note: '" + PKG_DISPLAY_NAME + "' contains ShaderGraph/layered materials; running standalone URP Lit fallback (install UnityTool for full ShaderGraph & depth-foam shaders).");
            }

            ConfigureFolderTextures(folderRel);
            Material mat = BuildFallbackMaterial(folderRel, man);

            string modelRel = FindModelAsset(folderRel, man);
            if (!string.IsNullOrEmpty(modelRel))
            {
                RemapModelMaterial(modelRel, mat);
                if (scene.isLoaded)
                    PlaceFallbackModel(modelRel, mat, rootGo != null ? rootGo.transform : null, man);
            }
        }

        AssetDatabase.SaveAssets();
        AssetDatabase.Refresh();
        if (rootGo != null) Selection.activeGameObject = rootGo;
        Debug.Log($"[1Click] Standalone package setup complete for '{PKG_DISPLAY_NAME}' ({subDirs.Count} part(s)).");
    }

    static FallbackManifest LoadFallbackManifest(string folderRel)
    {
        string abs = Path.GetFullPath(Path.Combine(Application.dataPath, "..", folderRel));
        if (!Directory.Exists(abs)) return null;
        string[] jsons = Directory.GetFiles(abs, "*_manifest.json");
        if (jsons.Length == 0) return null;
        try { return JsonUtility.FromJson<FallbackManifest>(File.ReadAllText(jsons[0])); }
        catch { return null; }
    }

    static void ConfigureFolderTextures(string folderRel)
    {
        string[] guids = AssetDatabase.FindAssets("t:Texture2D", new[] { folderRel });
        AssetDatabase.StartAssetEditing();
        try
        {
            foreach (string guid in guids)
            {
                string p = AssetDatabase.GUIDToAssetPath(guid);
                var imp = AssetImporter.GetAtPath(p) as TextureImporter;
                if (imp == null) continue;
                string stem = Path.GetFileNameWithoutExtension(p).ToLowerInvariant();
                bool dirty = false;
                if (stem.EndsWith("_normal") || stem.EndsWith("_nrm") || stem.EndsWith("_norm"))
                {
                    if (imp.textureType != TextureImporterType.NormalMap) { imp.textureType = TextureImporterType.NormalMap; dirty = true; }
                }
                else if (stem.EndsWith("_metallicsmoothness") || stem.EndsWith("_metallicgloss") ||
                         stem.EndsWith("_occlusion") || stem.EndsWith("_ao") ||
                         stem.EndsWith("_height") || stem.EndsWith("_displacement") ||
                         stem.EndsWith("_opacity") || stem.EndsWith("_alpha") ||
                         stem.EndsWith("_smoothness") || stem.EndsWith("_maskmap") || stem.Contains("_mask_"))
                {
                    if (imp.sRGBTexture) { imp.sRGBTexture = false; dirty = true; }
                }
                else if ((stem.EndsWith("_albedo") || stem.EndsWith("_basecolor") || stem.EndsWith("_diffuse") || stem.EndsWith("_basemap")) &&
                         imp.DoesSourceTextureHaveAlpha() && !imp.alphaIsTransparency)
                {
                    imp.alphaIsTransparency = true;
                    dirty = true;
                }
                if (dirty) imp.SaveAndReimport();
            }
        }
        finally { AssetDatabase.StopAssetEditing(); }
        AssetDatabase.Refresh();
    }

    static Material BuildFallbackMaterial(string folderRel, FallbackManifest man)
    {
        string matName = !string.IsNullOrEmpty(man?.material) ? man.material : Path.GetFileName(folderRel);
        string matPath = folderRel.TrimEnd('/') + "/" + matName.Replace(' ', '_') + "_Material.mat";
        Material mat = AssetDatabase.LoadAssetAtPath<Material>(matPath);
        if (mat == null)
        {
            Shader sh = Shader.Find("Universal Render Pipeline/Lit") ?? Shader.Find("Lit") ?? Shader.Find("Standard");
            if (sh == null) return null;
            mat = new Material(sh);
            AssetDatabase.CreateAsset(mat, matPath);
        }

        foreach (string guid in AssetDatabase.FindAssets("t:Texture2D", new[] { folderRel }))
        {
            string tp = AssetDatabase.GUIDToAssetPath(guid);
            Texture2D tex = AssetDatabase.LoadAssetAtPath<Texture2D>(tp);
            if (tex == null) continue;
            string stem = Path.GetFileNameWithoutExtension(tp).ToLowerInvariant();
            if (stem.Contains("_layer") && !stem.Contains("_layer0_")) continue;

            if (stem.EndsWith("_metallicsmoothness") || stem.EndsWith("_metallicgloss"))
            {
                if (mat.HasProperty("_MetallicGlossMap")) mat.SetTexture("_MetallicGlossMap", tex);
                if (mat.HasProperty("_Smoothness")) mat.SetFloat("_Smoothness", 1.0f);
                mat.EnableKeyword("_METALLICSPECGLOSSMAP");
            }
            else if (stem.EndsWith("_normal") || stem.EndsWith("_nrm") || stem.EndsWith("_norm"))
            {
                if (mat.HasProperty("_BumpMap")) mat.SetTexture("_BumpMap", tex);
                mat.EnableKeyword("_NORMALMAP");
            }
            else if (stem.EndsWith("_albedo") || stem.EndsWith("_basecolor") || stem.EndsWith("_diffuse") || stem.EndsWith("_basemap"))
            {
                if (mat.HasProperty("_BaseMap")) mat.SetTexture("_BaseMap", tex);
                if (mat.HasProperty("_MainTex")) mat.SetTexture("_MainTex", tex);
            }
            else if (stem.EndsWith("_occlusion") || stem.EndsWith("_ao"))
            {
                if (mat.HasProperty("_OcclusionMap")) mat.SetTexture("_OcclusionMap", tex);
                mat.EnableKeyword("_OCCLUSIONMAP");
            }
            else if (stem.EndsWith("_emission") || stem.EndsWith("_emissive"))
            {
                if (mat.HasProperty("_EmissionMap")) mat.SetTexture("_EmissionMap", tex);
                if (mat.HasProperty("_EmissionColor")) mat.SetColor("_EmissionColor", Color.white);
                mat.EnableKeyword("_EMISSION");
            }
            else if (stem.EndsWith("_height") || stem.EndsWith("_displacement"))
            {
                if (mat.HasProperty("_ParallaxMap")) mat.SetTexture("_ParallaxMap", tex);
                mat.EnableKeyword("_PARALLAXMAP");
            }
        }

        string mode = (man?.alpha_mode ?? "opaque").ToLowerInvariant();
        if (mode == "transparent" && mat.HasProperty("_Surface"))
        {
            mat.SetFloat("_Surface", 1f);
            mat.SetFloat("_ZWrite", 0f);
            mat.SetOverrideTag("RenderType", "Transparent");
            mat.EnableKeyword("_SURFACE_TYPE_TRANSPARENT");
            mat.renderQueue = (int)UnityEngine.Rendering.RenderQueue.Transparent;
        }
        else if (mode == "cutout" && mat.HasProperty("_AlphaClip"))
        {
            mat.SetFloat("_AlphaClip", 1f);
            mat.SetOverrideTag("RenderType", "TransparentCutout");
            mat.EnableKeyword("_ALPHATEST_ON");
            mat.renderQueue = (int)UnityEngine.Rendering.RenderQueue.AlphaTest;
        }
        EditorUtility.SetDirty(mat);
        return mat;
    }

    static string FindModelAsset(string folderRel, FallbackManifest man)
    {
        if (!string.IsNullOrEmpty(man?.fbx))
        {
            string p = folderRel.TrimEnd('/') + "/" + man.fbx;
            if (AssetDatabase.LoadAssetAtPath<GameObject>(p) != null) return p;
        }
        foreach (string guid in AssetDatabase.FindAssets("t:Model", new[] { folderRel }))
            return AssetDatabase.GUIDToAssetPath(guid);
        return null;
    }

    static void RemapModelMaterial(string modelRel, Material mat)
    {
        if (mat == null) return;
        var imp = AssetImporter.GetAtPath(modelRel) as ModelImporter;
        var prefab = AssetDatabase.LoadAssetAtPath<GameObject>(modelRel);
        if (imp == null || prefab == null) return;
        bool changed = false;
        foreach (var r in prefab.GetComponentsInChildren<Renderer>(true))
        {
            foreach (var sm in r.sharedMaterials)
            {
                if (sm == null || sm == mat) continue;
                imp.AddRemap(new AssetImporter.SourceAssetIdentifier(sm), mat);
                changed = true;
            }
        }
        if (changed) imp.SaveAndReimport();
    }

    static void PlaceFallbackModel(string modelRel, Material mat, Transform parent, FallbackManifest man)
    {
        var prefab = AssetDatabase.LoadAssetAtPath<GameObject>(modelRel);
        if (prefab == null) return;
        GameObject inst = (GameObject)PrefabUtility.InstantiatePrefab(prefab, SceneManager.GetActiveScene());
        if (inst == null) return;
        if (parent != null) inst.transform.SetParent(parent, false);
        if (PrefabUtility.IsPartOfPrefabInstance(inst))
            PrefabUtility.UnpackPrefabInstance(inst, PrefabUnpackMode.Completely, InteractionMode.UserAction);
        bool fbxIdentity = inst.transform.localPosition == Vector3.zero
                        && inst.transform.localRotation == Quaternion.identity;
        if (fbxIdentity)
        {
            if (man?.position != null && man.position.Length >= 3)
                inst.transform.localPosition = new Vector3(man.position[0], man.position[1], man.position[2]);
            if (man?.rotation_euler != null && man.rotation_euler.Length >= 3)
                inst.transform.localEulerAngles = new Vector3(man.rotation_euler[0], man.rotation_euler[1], man.rotation_euler[2]);
            if (man?.scale != null && man.scale.Length >= 3)
                inst.transform.localScale = new Vector3(man.scale[0], man.scale[1], man.scale[2]);
        }
        if (mat != null)
        {
            foreach (var r in inst.GetComponentsInChildren<Renderer>(true))
            {
                var mats = new Material[Math.Max(1, r.sharedMaterials.Length)];
                for (int i = 0; i < mats.Length; i++) mats[i] = mat;
                r.sharedMaterials = mats;
            }
        }
        EditorSceneManager.MarkSceneDirty(SceneManager.GetActiveScene());
    }
}
#endif
