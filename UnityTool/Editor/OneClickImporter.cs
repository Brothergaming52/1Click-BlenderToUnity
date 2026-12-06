// 1Click Unity 6 — Editor/OneClickImporter.cs
// =========================================================
// Open via:  Tools > 1Click > Material Importer  (Alt+I)

#if UNITY_EDITOR
using System;
using System.Collections.Generic;
using System.IO;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.SceneManagement;

namespace OneClick
{
    public class OneClickImporter : EditorWindow
    {
        private string _exportFolder      = "";
        private string _lastCheckedFolder = null;
        private string _modelPath         = "";
        private string _importRoot        = "Assets/1Click_Imports";
        private string _matName           = "";
        private string _detectedMode      = "";
        private string _detectedBadges    = "";
        private int    _detectedLayers    = 0;
        private bool   _unpackPrefab      = true;
        private bool   _placeInScene      = true;
        private bool   _centerInView      = true;
        private bool   _preferLayered     = true;
        private bool   _generateShaderGraph = true;

        private string  _status   = "";
        private bool    _statusOk = true;
        private Vector2 _scroll;

        const string PREF_FOLDER      = "1Click_ExportFolder";
        const string PREF_MODEL       = "1Click_ModelPath";
        const string PREF_ROOT        = "1Click_ImportRoot";
        const string PREF_LAYERED     = "1Click_PreferLayered";
        const string PREF_SHADERGRAPH = "1Click_GenerateShaderGraph";

        [MenuItem("Tools/1Click/Material Importer &i")]
        public static void ShowWindow()
            => GetWindow<OneClickImporter>("1Click Importer").minSize = new Vector2(440, 520);

        void OnEnable()
        {
            _exportFolder        = EditorPrefs.GetString(PREF_FOLDER, _exportFolder);
            _modelPath           = EditorPrefs.GetString(PREF_MODEL,  _modelPath);
            _importRoot          = EditorPrefs.GetString(PREF_ROOT,   _importRoot);
            _preferLayered       = EditorPrefs.GetBool(PREF_LAYERED,  _preferLayered);
            _generateShaderGraph = EditorPrefs.GetBool(PREF_SHADERGRAPH, _generateShaderGraph);
        }

        void OnDisable()
        {
            EditorPrefs.SetString(PREF_FOLDER, _exportFolder);
            EditorPrefs.SetString(PREF_MODEL,  _modelPath);
            EditorPrefs.SetString(PREF_ROOT,   _importRoot);
            EditorPrefs.SetBool(PREF_LAYERED,  _preferLayered);
            EditorPrefs.SetBool(PREF_SHADERGRAPH, _generateShaderGraph);
        }

        void SetExportFolder(string picked)
        {
            if (string.IsNullOrEmpty(picked)) return;
            _exportFolder      = picked;
            _lastCheckedFolder = null;
            // Clear stale model path from another folder so new folder auto-detects cleanly
            if (!string.IsNullOrEmpty(_modelPath))
            {
                string mDir = Path.GetDirectoryName(_modelPath) ?? "";
                if (!mDir.StartsWith(picked, StringComparison.OrdinalIgnoreCase))
                    _modelPath = "";
            }
        }

        void OnGUI()
        {
            _scroll = EditorGUILayout.BeginScrollView(_scroll);

            GUIStyle header = new GUIStyle(EditorStyles.boldLabel)
                { fontSize = 14, alignment = TextAnchor.MiddleCenter };
            EditorGUILayout.Space(6);
            EditorGUILayout.LabelField("1Click  Unity 6 Material Importer", header);
            EditorGUILayout.Space(4);
            OneClickUI.HRule();

            // ── 1) Blender export folder ──
            OneClickUI.Section("① Blender Export Folder");
            EditorGUILayout.LabelField("Pick <ObjectName> folder (or root textures_go_here):", EditorStyles.miniLabel);
            EditorGUILayout.BeginHorizontal();
            string typedFolder = EditorGUILayout.TextField(_exportFolder);
            if (!string.Equals(typedFolder, _exportFolder, StringComparison.Ordinal))
                SetExportFolder(typedFolder);
            if (GUILayout.Button("…", GUILayout.Width(28)))
            {
                string picked = EditorUtility.OpenFolderPanel("Select Blender Export Folder", _exportFolder, "");
                if (!string.IsNullOrEmpty(picked))
                    SetExportFolder(picked);
            }
            EditorGUILayout.EndHorizontal();

            var validSubs = new List<string>();
            if (Directory.Exists(_exportFolder) &&
                Directory.GetFiles(_exportFolder, "*_manifest.json").Length == 0)
            {
                foreach (string d in Directory.GetDirectories(_exportFolder))
                {
                    if (Directory.GetFiles(d, "*_manifest.json").Length > 0 || FindFirstModelInDir(d) != null)
                        validSubs.Add(d);
                }
                if (validSubs.Count == 1 && string.IsNullOrEmpty(_modelPath))
                {
                    SetExportFolder(validSubs[0]);
                }
                else if (validSubs.Count > 1)
                {
                    EditorGUILayout.LabelField($"  Package root detected ({validSubs.Count} object folders):", EditorStyles.miniLabel);
                    int perRow = 3;
                    for (int i = 0; i < validSubs.Count; i += perRow)
                    {
                        EditorGUILayout.BeginHorizontal();
                        for (int j = i; j < Math.Min(i + perRow, validSubs.Count); j++)
                        {
                            string sub = validSubs[j];
                            if (GUILayout.Button(Path.GetFileName(sub)))
                            {
                                SetExportFolder(sub);
                                Repaint();
                            }
                        }
                        EditorGUILayout.EndHorizontal();
                    }
                }
            }

            string resolvedSource = ResolveSourceFolder(_exportFolder, _modelPath);

            if (!string.Equals(_lastCheckedFolder, resolvedSource, StringComparison.Ordinal))
            {
                _lastCheckedFolder = resolvedSource;
                var manifest = OneClickUtils.LoadManifest(resolvedSource, _modelPath);
                _matName        = manifest?.material ?? "";
                _detectedMode   = manifest?.export_mode ?? "";
                _detectedLayers = manifest?.layers != null ? manifest.layers.Length : 0;

                var badges = new List<string>();
                if (manifest != null)
                {
                    if (string.Equals(manifest.mask_mode, "orthogonal", StringComparison.OrdinalIgnoreCase)) badges.Add("OrthoMasks");
                    if (manifest.height_blend)      badges.Add("HeightLerp");
                    if (manifest.has_clearcoat)     badges.Add("ComplexLit");
                    if (!string.IsNullOrEmpty(manifest.detail_normal)) badges.Add("DetailNormal");
                    if (manifest.triplanar)         badges.Add("Triplanar");
                    if (manifest.slope_mask)        badges.Add("SlopeMask");
                    if (manifest.vertex_color_mask) badges.Add("VertexColor");
                    if (manifest.needs_shader_graph)badges.Add("ShaderGraph");
                    if (!string.IsNullOrEmpty(manifest.udim_mode)) badges.Add($"UDIM:{manifest.udim_mode}");
                }
                _detectedBadges = string.Join(", ", badges);

                if (!string.IsNullOrEmpty(manifest?.fbx))
                {
                    string candidate = Path.Combine(resolvedSource, manifest.fbx);
                    if (File.Exists(candidate))
                        _modelPath = candidate;
                }
            }
            if (!string.IsNullOrEmpty(_matName))
            {
                string extra = string.IsNullOrEmpty(_detectedMode) ? "" : $"  [mode: {_detectedMode}]";
                if (_detectedLayers > 0) extra += $" ({_detectedLayers} layers)";
                if (!string.IsNullOrEmpty(_detectedBadges)) extra += $" [{_detectedBadges}]";
                EditorGUILayout.LabelField($"  Material: {_matName}{extra}", EditorStyles.miniLabel);
            }

            // ── 2) Model file ──
            EditorGUILayout.Space(6);
            OneClickUI.Section("② Model File  (.fbx / .obj / .dae)");
            EditorGUILayout.BeginHorizontal();
            _modelPath = EditorGUILayout.TextField(_modelPath);
            if (GUILayout.Button("…", GUILayout.Width(28)))
            {
                string startDir = File.Exists(_modelPath)
                    ? Path.GetDirectoryName(_modelPath)
                    : (Directory.Exists(_exportFolder) ? _exportFolder : "");
                string picked = EditorUtility.OpenFilePanelWithFilters(
                    "Select Model File", startDir,
                    new[] { "3D Models", "fbx,obj,dae,3ds,blend", "All files", "*" });
                if (!string.IsNullOrEmpty(picked)) _modelPath = picked;
            }
            EditorGUILayout.EndHorizontal();

            // ── 3) Destination inside project ──
            EditorGUILayout.Space(6);
            OneClickUI.Section("③ Import Destination (inside Assets/)");
            _importRoot = EditorGUILayout.TextField("Assets sub-path:", _importRoot);

            // ── 4) Options ──
            EditorGUILayout.Space(6);
            OneClickUI.Section("④ Options");
            _preferLayered       = EditorGUILayout.Toggle("Use Layered Shader if exported", _preferLayered);
            _generateShaderGraph = EditorGUILayout.Toggle("Generate Shader Graph (Reflection)", _generateShaderGraph);
            _unpackPrefab        = EditorGUILayout.Toggle("Unpack prefab in scene",          _unpackPrefab);
            _placeInScene        = EditorGUILayout.Toggle("Add model to active scene",       _placeInScene);
            _centerInView        = EditorGUILayout.Toggle("Center on scene origin",          _centerInView);

            OneClickUI.HRule();

            bool isPackageRoot = validSubs.Count > 1 && Directory.GetFiles(_exportFolder, "*_manifest.json").Length == 0;
            bool canRun = isPackageRoot || (Directory.Exists(_exportFolder) && File.Exists(_modelPath));
            if (!canRun)
            {
                EditorGUILayout.HelpBox(
                    "Set a valid package root, object export folder, OR model file to continue.",
                    MessageType.Warning);
            }

            GUI.enabled = canRun;
            EditorGUILayout.Space(4);
            GUILayout.BeginHorizontal();
            GUILayout.FlexibleSpace();
            GUIStyle btn = new GUIStyle(GUI.skin.button)
                { fontSize = 13, fixedHeight = 36, fixedWidth = 300 };
            string btnLabel = isPackageRoot
                ? $"⑤  Import Package ({validSubs.Count} Objects)"
                : "⑤  Import & Setup";
            if (GUILayout.Button(btnLabel, btn))
                RunImport(isPackageRoot);
            GUILayout.FlexibleSpace();
            GUILayout.EndHorizontal();
            EditorGUILayout.Space(4);
            GUI.enabled = true;

            if (!string.IsNullOrEmpty(_status))
            {
                EditorGUILayout.HelpBox(_status,
                    _statusOk ? MessageType.Info : MessageType.Error);
            }

            EditorGUILayout.EndScrollView();
        }

        void RunImport(bool asPackage = false)
        {
            try
            {
                _status   = "Working…";
                _statusOk = true;
                Repaint();

                string destRel = asPackage
                    ? ImportPackage(_exportFolder, _importRoot,
                                    _unpackPrefab, _placeInScene, _centerInView,
                                    _preferLayered, _generateShaderGraph)
                    : Import(_exportFolder, _modelPath, _importRoot,
                             _unpackPrefab, _placeInScene, _centerInView,
                             _preferLayered, _generateShaderGraph);
                _status   = $"✔  Done!  Assets at: {destRel}";
                _statusOk = true;
            }
            catch (Exception ex)
            {
                _status   = $"❌ {ex.Message}";
                _statusOk = false;
                Debug.LogException(ex);
            }
            Repaint();
        }

        public static string ImportPackage(string packageFolder,
                                           string importRoot = "Assets/1Click_Imports",
                                           bool unpackPrefab = true,
                                           bool placeInScene = true,
                                           bool centerInView = true,
                                           bool preferLayered = true,
                                           bool generateShaderGraph = true)
        {
            string pkgAbs = ResolveToAbsolutePath(packageFolder);
            if (string.IsNullOrEmpty(pkgAbs) || !Directory.Exists(pkgAbs))
                throw new DirectoryNotFoundException("Package folder not found: " + packageFolder);

            var subDirs = new List<string>();
            foreach (string d in Directory.GetDirectories(pkgAbs))
            {
                string name = Path.GetFileName(d);
                if (name.StartsWith(".")) continue;
                if (Directory.GetFiles(d, "*_manifest.json").Length > 0 || FindFirstModelInDir(d) != null)
                    subDirs.Add(d);
            }
            if (subDirs.Count == 0)
            {
                string singleModel = FindFirstModelInDir(pkgAbs);
                if (!string.IsNullOrEmpty(singleModel))
                    return Import(packageFolder, singleModel, importRoot, unpackPrefab, placeInScene, centerInView, preferLayered, generateShaderGraph);
                throw new InvalidOperationException("No object folders or models found inside: " + packageFolder);
            }

            OneClickManifest firstMan = OneClickUtils.LoadManifest(subDirs[0]);
            string pkgName = !string.IsNullOrEmpty(firstMan?.parent_name)
                ? firstMan.parent_name
                : Path.GetFileName(pkgAbs.TrimEnd('/', '\\'));
            string safePkg = OneClickUtils.Sanitize(pkgName);
            if (string.IsNullOrEmpty(safePkg)) safePkg = "ImportedPackage";

            bool insideAssets = TryGetAssetsRelativePath(pkgAbs, out string pkgAssetsRel);
            string baseRoot = insideAssets ? pkgAssetsRel : $"{OneClickUtils.NormalizeAssetsRoot(importRoot)}/{safePkg}";

            GameObject parentGo = null;
            if (placeInScene)
            {
                Scene scene = SceneManager.GetActiveScene();
                if (scene.isLoaded)
                {
                    parentGo = GameObject.Find(pkgName);
                    if (parentGo == null)
                    {
                        parentGo = new GameObject(pkgName);
                        Undo.RegisterCreatedObjectUndo(parentGo, "1Click: Place Package");
                    }
                    if (centerInView)
                    {
                        parentGo.transform.position = Vector3.zero;
                        parentGo.transform.rotation = Quaternion.identity;
                        parentGo.transform.localScale = Vector3.one;
                    }
                    else if (SceneView.lastActiveSceneView != null && SceneView.lastActiveSceneView.camera != null)
                    {
                        Camera cam = SceneView.lastActiveSceneView.camera;
                        parentGo.transform.position = cam.transform.position + cam.transform.forward * 3f;
                    }
                }
            }

            foreach (string subDir in subDirs)
            {
                string modelFile = FindFirstModelInDir(subDir);
                if (string.IsNullOrEmpty(modelFile))
                {
                    var man = OneClickUtils.LoadManifest(subDir);
                    if (!string.IsNullOrEmpty(man?.fbx))
                    {
                        string cand = Path.Combine(subDir, man.fbx);
                        if (File.Exists(cand)) modelFile = cand;
                    }
                }
                if (string.IsNullOrEmpty(modelFile))
                {
                    Debug.LogWarning($"[1Click] Package item skipped (no FBX/model found): {subDir}");
                    continue;
                }

                string partTargetRoot = insideAssets ? pkgAssetsRel : baseRoot;
                Import(subDir, modelFile, partTargetRoot, unpackPrefab, placeInScene, centerInView: false,
                       preferLayered: preferLayered, generateShaderGraph: generateShaderGraph,
                       parent: parentGo != null ? parentGo.transform : null,
                       preserveTransform: true);
            }

            if (parentGo != null)
            {
                EditorSceneManager.MarkSceneDirty(SceneManager.GetActiveScene());
                Selection.activeGameObject = parentGo;
                if (SceneView.lastActiveSceneView != null)
                    SceneView.lastActiveSceneView.FrameSelected();
            }

            Debug.Log($"[1Click] Package import complete ({subDirs.Count} object(s)) → {baseRoot}");
            return baseRoot;
        }

        public static string Import(string exportFolder, string modelPath,
                                    string importRoot = "Assets/1Click_Imports",
                                    bool unpackPrefab = true,
                                    bool placeInScene = true,
                                    bool centerInView = true,
                                    bool preferLayered = true,
                                    bool generateShaderGraph = true,
                                    Transform parent = null,
                                    bool preserveTransform = false)
        {
            string sourceFolder = ResolveToAbsolutePath(ResolveSourceFolder(exportFolder, modelPath));
            var    manifest     = OneClickUtils.LoadManifest(sourceFolder, modelPath);

            string objName = !string.IsNullOrEmpty(manifest?.@object) ? manifest.@object
                           : !string.IsNullOrEmpty(manifest?.material) ? manifest.material
                           : Path.GetFileName(sourceFolder.TrimEnd('/', '\\'));
            if (string.IsNullOrEmpty(objName)) objName = "Material";
            string safeObj = OneClickUtils.Sanitize(objName);
            if (string.IsNullOrEmpty(safeObj)) safeObj = "Material";

            bool alreadyInAssets = TryGetAssetsRelativePath(sourceFolder, out string inAssetsRel);
            string destRel = alreadyInAssets ? inAssetsRel : $"{OneClickUtils.NormalizeAssetsRoot(importRoot)}/{safeObj}";
            string destAbs = Path.GetFullPath(Path.Combine(Application.dataPath, "..", destRel));
            Directory.CreateDirectory(destAbs);

            OneClickPostprocessor.IsImportingBatch = true;
            bool anyCopied = false;
            try
            {
                if (!alreadyInAssets)
                {
                    HashSet<string> allowedTex = null;
                    if (manifest?.unity_textures != null && manifest.unity_textures.Length > 0)
                        allowedTex = new HashSet<string>(manifest.unity_textures, StringComparer.OrdinalIgnoreCase);

                    string[] copyExts = { ".png", ".jpg", ".jpeg", ".tga", ".tif", ".tiff", ".bmp", ".exr", ".hdr", ".json" };
                    foreach (string src in Directory.GetFiles(sourceFolder))
                    {
                        string ext  = Path.GetExtension(src).ToLowerInvariant();
                        string name = Path.GetFileName(src);
                        if (Array.IndexOf(copyExts, ext) < 0) continue;
                        if (ext != ".json" && allowedTex != null && !allowedTex.Contains(name)) continue;
                        if (CopyIfChanged(src, Path.Combine(destAbs, name)))
                            anyCopied = true;
                    }

                    string modelDest = Path.Combine(destAbs, Path.GetFileName(modelPath));
                    if (CopyIfChanged(modelPath, modelDest))
                        anyCopied = true;

                    if (anyCopied)
                        AssetDatabase.Refresh();
                }

                TextureConfigurator.ConfigureAll(destRel);

                string modelRelPath = $"{destRel}/{Path.GetFileName(modelPath)}";
                var matNames = new List<string>();
                if (manifest?.materials != null && manifest.materials.Length > 0)
                    matNames.AddRange(manifest.materials);
                else
                    matNames.Add(!string.IsNullOrEmpty(manifest?.material) ? manifest.material : objName);

                var builtMats = new Dictionary<string, Material>(StringComparer.OrdinalIgnoreCase);
                Material firstMat = null;
                foreach (string mn in matNames)
                {
                    if (string.IsNullOrEmpty(mn)) continue;
                    Material m = MaterialBuilder.BuildMaterial(
                        mn, destRel, modelRelPath, saveAssets: false,
                        preferLayered: preferLayered,
                        generateShaderGraph: generateShaderGraph);
                    if (m != null)
                    {
                        builtMats[mn] = m;
                        builtMats[OneClickUtils.Sanitize(mn)] = m;
                        if (firstMat == null) firstMat = m;
                    }
                }

                // Ensure all built .mat assets are persisted before ModelImporter remapping & scene placement
                AssetDatabase.SaveAssets();

                // Remap materials onto the FBX/ModelImporter asset so the Project prefab itself stays wired
                RemapModelImporterMaterials(modelRelPath, builtMats, firstMat);

                if (placeInScene)
                    ScenePlacer.PlaceModel(modelRelPath, builtMats, firstMat, unpackPrefab, centerInView, parent, preserveTransform, manifest);

                AssetDatabase.SaveAssets();
                AssetDatabase.Refresh();
            }
            finally
            {
                OneClickPostprocessor.IsImportingBatch = false;
            }

            Debug.Log($"[1Click] Import complete → {destRel}");
            return destRel;
        }

        static string ResolveToAbsolutePath(string path)
        {
            if (string.IsNullOrEmpty(path)) return "";
            string norm = path.Replace('\\', '/').Trim();
            if (norm.Equals("Assets", StringComparison.OrdinalIgnoreCase) ||
                norm.StartsWith("Assets/", StringComparison.OrdinalIgnoreCase))
            {
                return Path.GetFullPath(Path.Combine(Application.dataPath, "..", norm));
            }
            return Path.GetFullPath(path);
        }

        static bool TryGetAssetsRelativePath(string absPath, out string assetsRel)
        {
            assetsRel = null;
            if (string.IsNullOrEmpty(absPath)) return false;
            string dataAbs = Path.GetFullPath(Application.dataPath).Replace('\\', '/').TrimEnd('/');
            string targetAbs = Path.GetFullPath(absPath).Replace('\\', '/').TrimEnd('/');
            if (targetAbs.Equals(dataAbs, StringComparison.OrdinalIgnoreCase))
            {
                assetsRel = "Assets";
                return true;
            }
            if (targetAbs.StartsWith(dataAbs + "/", StringComparison.OrdinalIgnoreCase))
            {
                assetsRel = "Assets" + targetAbs.Substring(dataAbs.Length);
                return true;
            }
            return false;
        }

        static string FindFirstModelInDir(string dir)
        {
            if (string.IsNullOrEmpty(dir) || !Directory.Exists(dir)) return null;
            foreach (string ext in new[] { "*.fbx", "*.obj", "*.dae", "*.3ds" })
            {
                string[] hits = Directory.GetFiles(dir, ext);
                if (hits.Length > 0) return hits[0];
            }
            return null;
        }

        internal static void RemapModelImporterMaterials(
            string modelRelPath, Dictionary<string, Material> builtMats, Material fallbackMat)
        {
            if ((builtMats == null || builtMats.Count == 0) && fallbackMat == null) return;
            var importer = AssetImporter.GetAtPath(modelRelPath) as ModelImporter;
            if (importer == null) return;

            var prefab = AssetDatabase.LoadAssetAtPath<GameObject>(modelRelPath);
            if (prefab == null) return;

            var distinct = new HashSet<Material>();
            if (builtMats != null)
                foreach (var m in builtMats.Values) if (m != null) distinct.Add(m);

            bool changed = false;
            foreach (var r in prefab.GetComponentsInChildren<Renderer>(true))
            {
                foreach (var sm in r.sharedMaterials)
                {
                    if (sm == null) continue;
                    Material target = null;
                    if (builtMats != null)
                    {
                        if (!builtMats.TryGetValue(sm.name, out target))
                            builtMats.TryGetValue(OneClickUtils.Sanitize(sm.name), out target);
                    }
                    if (target == null && distinct.Count <= 1)
                        target = fallbackMat;
                    if (target != null && target != sm)
                    {
                        importer.AddRemap(new AssetImporter.SourceAssetIdentifier(sm), target);
                        changed = true;
                    }
                }
            }
            if (changed)
                importer.SaveAndReimport();
        }

        static string ResolveSourceFolder(string exportFolder, string modelPath)
        {
            if (Directory.Exists(exportFolder))
            {
                if (Directory.GetFiles(exportFolder, "*_manifest.json").Length > 0)
                    return exportFolder;

                var valid = new List<string>();
                foreach (string d in Directory.GetDirectories(exportFolder))
                    if (Directory.GetFiles(d, "*_manifest.json").Length > 0)
                        valid.Add(d);
                if (valid.Count == 1)
                    return valid[0];
            }
            if (!string.IsNullOrEmpty(modelPath) && File.Exists(modelPath))
            {
                string modelDir = Path.GetDirectoryName(modelPath);
                if (!string.IsNullOrEmpty(modelDir) && Directory.Exists(modelDir))
                {
                    if (Directory.GetFiles(modelDir, "*_manifest.json").Length > 0 ||
                        Directory.GetFiles(modelDir, "*.png").Length > 0 ||
                        Directory.GetFiles(modelDir, "*.jpg").Length > 0)
                        return modelDir;
                }
            }
            return exportFolder;
        }

        static bool CopyIfChanged(string src, string dst)
        {
            if (File.Exists(dst))
            {
                var sInfo = new FileInfo(src);
                var dInfo = new FileInfo(dst);
                if (sInfo.Length == dInfo.Length &&
                    sInfo.LastWriteTimeUtc == dInfo.LastWriteTimeUtc)
                    return false;
            }
            File.Copy(src, dst, overwrite: true);
            return true;
        }
    }

    static class OneClickUI
    {
        public static void Section(string label)
        {
            GUIStyle s = new GUIStyle(EditorStyles.boldLabel) { fontSize = 11 };
            EditorGUILayout.LabelField(label, s);
        }

        public static void HRule()
        {
            Rect r = EditorGUILayout.GetControlRect(false, 1);
            EditorGUI.DrawRect(r, new Color(0.3f, 0.3f, 0.3f, 0.5f));
            EditorGUILayout.Space(4);
        }
    }
}
#endif
