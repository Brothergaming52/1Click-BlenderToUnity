// 1Click Unity 6 — Editor/OneClickPostprocessor.cs
// ==================================================
// AssetPostprocessor: auto-configures textures and builds/wires materials
// inside 1Click_Imports folders or any folder containing a *_manifest.json.

#if UNITY_EDITOR
using System;
using System.Collections.Generic;
using System.IO;
using UnityEditor;
using UnityEngine;

namespace OneClick
{
    public class OneClickPostprocessor : AssetPostprocessor
    {
        internal static bool IsImportingBatch = false;

        private static readonly string[] _modelExts = { ".fbx", ".obj", ".dae", ".3ds" };
        private static readonly string[] _texExts   = { ".png", ".jpg", ".jpeg", ".tga", ".tif", ".tiff", ".bmp", ".exr", ".hdr" };

        private static readonly HashSet<string> _pendingTexFolders     = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        private static readonly HashSet<string> _pendingTouchedFolders = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        private static readonly HashSet<string> _pendingImportedModels = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        private static bool _flushScheduled = false;

        public override uint GetVersion() => 2;

        static bool IsOneClickAsset(string path)
        {
            if (string.IsNullOrEmpty(path)) return false;
            if (path.Contains("1Click_Import")) return true;
            string folder = Path.GetDirectoryName(path);
            return !string.IsNullOrEmpty(folder) && Directory.Exists(folder) &&
                   Directory.GetFiles(folder, "*_manifest.json").Length > 0;
        }

        void OnPreprocessModel()
        {
            if (!IsOneClickAsset(assetPath)) return;
            string ext = Path.GetExtension(assetPath).ToLowerInvariant();
            if (!Array.Exists(_modelExts, e => e == ext)) return;

            var imp = assetImporter as ModelImporter;
            if (imp == null) return;

            imp.isReadable          = false;
            imp.generateSecondaryUV = true;
            imp.importNormals       = ModelImporterNormals.Import;
            imp.importTangents      = ModelImporterTangents.CalculateMikk;
        }

        void OnPostprocessModel(GameObject root)
        {
            if (IsImportingBatch || !IsOneClickAsset(assetPath)) return;
            string ext = Path.GetExtension(assetPath).ToLowerInvariant();
            if (!Array.Exists(_modelExts, e => e == ext)) return;

            string folder = (Path.GetDirectoryName(assetPath) ?? "").Replace('\\', '/');
            if (string.IsNullOrEmpty(folder)) return;

            var manifest = OneClickUtils.LoadManifest(folder, assetPath);
            var matMap   = new Dictionary<string, Material>(StringComparer.OrdinalIgnoreCase);
            Material fallback = null;

            if (manifest?.materials != null && manifest.materials.Length > 0)
            {
                foreach (string mn in manifest.materials)
                {
                    var detail = MaterialBuilder.FindMaterialDetail(manifest, mn);
                    bool hasLayered = MaterialBuilder.HasLayeredData(manifest, detail);
                    bool preferLayered = MaterialBuilder.ShouldPreferLayered(manifest, false, hasLayered);
                    bool preferSg = MaterialBuilder.ShouldPreferShaderGraph(manifest, detail, hasLayered);
                    Material m = FindBuiltMaterial(folder, mn, preferLayered, preferSg);
                    if (m != null)
                    {
                        matMap[mn] = m;
                        matMap[OneClickUtils.Sanitize(mn)] = m;
                        if (fallback == null) fallback = m;
                    }
                }
            }
            else
            {
                string matName = manifest?.material ?? Path.GetFileNameWithoutExtension(assetPath);
                var detail = MaterialBuilder.FindMaterialDetail(manifest, matName);
                bool hasLayered = MaterialBuilder.HasLayeredData(manifest, detail);
                bool preferLayered = MaterialBuilder.ShouldPreferLayered(manifest, false, hasLayered);
                bool preferSg = MaterialBuilder.ShouldPreferShaderGraph(manifest, detail, hasLayered);
                fallback = FindBuiltMaterial(folder, matName, preferLayered, preferSg);
                if (fallback != null)
                    matMap[matName] = fallback;
            }

            if (fallback == null && matMap.Count == 0) return;

            var distinct = new HashSet<Material>(matMap.Values);
            foreach (var r in root.GetComponentsInChildren<Renderer>(true))
            {
                var src  = r.sharedMaterials;
                var mats = new Material[src.Length];
                for (int i = 0; i < mats.Length; i++)
                {
                    Material chosen = null;
                    if (src[i] != null)
                    {
                        if (!matMap.TryGetValue(src[i].name, out chosen))
                            matMap.TryGetValue(OneClickUtils.Sanitize(src[i].name), out chosen);
                    }
                    if (chosen == null && distinct.Count <= 1)
                        chosen = fallback;
                    mats[i] = chosen ?? src[i];
                }
                r.sharedMaterials = mats;
            }
            Debug.Log($"[1Click] AutoPostprocessor: wired materials onto '{root.name}'");
        }

        static Material FindBuiltMaterial(string folder, string matName, bool preferLayered, bool preferSg = false)
        {
            string safe = OneClickUtils.Sanitize(matName);
            if (string.IsNullOrEmpty(safe)) return null;
            if (preferSg)
            {
                var sg = AssetDatabase.LoadAssetAtPath<Material>($"{folder}/{safe}_ShaderGraph.mat");
                if (sg != null) return sg;
            }
            if (preferLayered)
            {
                var lm = AssetDatabase.LoadAssetAtPath<Material>($"{folder}/{safe}_Layered.mat");
                if (lm != null) return lm;
            }
            var mat = AssetDatabase.LoadAssetAtPath<Material>($"{folder}/{safe}_Material.mat");
            return mat != null ? mat : AssetDatabase.LoadAssetAtPath<Material>($"{folder}/{safe}_ShaderGraph.mat");
        }

        static void OnPostprocessAllAssets(
            string[] imported, string[] deleted, string[] moved, string[] movedFrom)
        {
            if (IsImportingBatch) return;

            bool anyQueued = false;
            foreach (string path in imported)
            {
                if (!IsOneClickAsset(path)) continue;
                string ext    = Path.GetExtension(path).ToLowerInvariant();
                string folder = (Path.GetDirectoryName(path) ?? "").Replace('\\', '/');
                if (string.IsNullOrEmpty(folder)) continue;

                if (Array.IndexOf(_texExts, ext) >= 0)
                {
                    _pendingTexFolders.Add(folder);
                    _pendingTouchedFolders.Add(folder);
                    anyQueued = true;
                }
                else if (Array.IndexOf(_modelExts, ext) >= 0)
                {
                    _pendingTouchedFolders.Add(folder);
                    _pendingImportedModels.Add(path.Replace('\\', '/'));
                    anyQueued = true;
                }
                else if (ext == ".json")
                {
                    _pendingTouchedFolders.Add(folder);
                    anyQueued = true;
                }
            }

            if (anyQueued && !_flushScheduled)
            {
                _flushScheduled = true;
                EditorApplication.delayCall += FlushPendingFolders;
            }
        }

        static void FlushPendingFolders()
        {
            _flushScheduled = false;
            if (_pendingTexFolders.Count == 0 && _pendingTouchedFolders.Count == 0)
                return;

            var texFolders     = new List<string>(_pendingTexFolders);
            var touchedFolders = new List<string>(_pendingTouchedFolders);
            var importedModels = new HashSet<string>(_pendingImportedModels, StringComparer.OrdinalIgnoreCase);
            _pendingTexFolders.Clear();
            _pendingTouchedFolders.Clear();
            _pendingImportedModels.Clear();

            bool prevBatch = IsImportingBatch;
            IsImportingBatch = true;
            try
            {
                foreach (string folder in texFolders)
                {
                    if (AssetDatabase.IsValidFolder(folder))
                        TextureConfigurator.ConfigureAll(folder, refreshAssetDatabase: false);
                }

                foreach (string folder in touchedFolders)
                {
                    if (!AssetDatabase.IsValidFolder(folder)) continue;
                    if (AssetDatabase.FindAssets("t:Texture2D", new[] { folder }).Length == 0) continue;

                    // Locate models in this folder (handles both FBX-first and textures-first drop orders)
                    var modelPaths = new List<string>();
                    foreach (string guid in AssetDatabase.FindAssets("t:Model", new[] { folder }))
                    {
                        string mp = AssetDatabase.GUIDToAssetPath(guid);
                        string ext = Path.GetExtension(mp).ToLowerInvariant();
                        if (Array.IndexOf(_modelExts, ext) >= 0)
                            modelPaths.Add(mp);
                    }
                    if (modelPaths.Count == 0) continue;

                    foreach (string modelPath in modelPaths)
                    {
                        var manifest = OneClickUtils.LoadManifest(folder, modelPath);
                        var matNames = new List<string>();
                        if (manifest?.materials != null && manifest.materials.Length > 0)
                            matNames.AddRange(manifest.materials);
                        else
                            matNames.Add(!string.IsNullOrEmpty(manifest?.material)
                                ? manifest.material
                                : Path.GetFileNameWithoutExtension(modelPath));

                        var builtMats = new Dictionary<string, Material>(StringComparer.OrdinalIgnoreCase);
                        Material firstMat = null;
                        bool anyNew = false;

                        foreach (string mn in matNames)
                        {
                            if (string.IsNullOrEmpty(mn)) continue;
                            string safe = OneClickUtils.Sanitize(mn);
                            var detail = MaterialBuilder.FindMaterialDetail(manifest, mn);
                            bool hasLayered = MaterialBuilder.HasLayeredData(manifest, detail);
                            bool preferLayered = MaterialBuilder.ShouldPreferLayered(manifest, false, hasLayered);
                            bool preferSg = MaterialBuilder.ShouldPreferShaderGraph(manifest, detail, hasLayered);
                            string matPath = preferSg
                                ? $"{folder}/{safe}_ShaderGraph.mat"
                                : (preferLayered ? $"{folder}/{safe}_Layered.mat" : $"{folder}/{safe}_Material.mat");
                            bool existed = AssetDatabase.LoadAssetAtPath<Material>(matPath) != null;

                            Material m = MaterialBuilder.BuildMaterial(
                                mn, folder, modelPath, saveAssets: false,
                                preferLayered: preferLayered,
                                generateShaderGraph: true);
                            if (m != null)
                            {
                                builtMats[mn] = m;
                                builtMats[safe] = m;
                                if (firstMat == null) firstMat = m;
                                if (!existed) anyNew = true;
                            }
                        }

                        AssetDatabase.SaveAssets();
                        if (anyNew || importedModels.Contains(modelPath.Replace('\\', '/')))
                            OneClickImporter.RemapModelImporterMaterials(modelPath, builtMats, firstMat);
                    }
                }
            }
            finally
            {
                IsImportingBatch = prevBatch;
            }
        }
    }
}
#endif
