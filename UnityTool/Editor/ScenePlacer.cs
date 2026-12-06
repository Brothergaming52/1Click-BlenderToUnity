// 1Click Unity 6 — Editor/ScenePlacer.cs
// ========================================
// Instantiates the imported model in the currently active scene,
// assigns the material(s) to every renderer, optionally unpacks the
// prefab completely, and frames it in the Scene view.

#if UNITY_EDITOR
using System.Collections.Generic;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.SceneManagement;

namespace OneClick
{
    public static class ScenePlacer
    {
        public static void PlaceModel(string modelRelPath, Material mat,
                                      bool unpackPrefab, bool centerOnOrigin)
        {
            var map = new Dictionary<string, Material>();
            if (mat != null) map[mat.name] = mat;
            PlaceModel(modelRelPath, map, mat, unpackPrefab, centerOnOrigin);
        }

        public static void PlaceModel(string modelRelPath,
                                      Dictionary<string, Material> matMap,
                                      Material fallbackMat,
                                      bool unpackPrefab, bool centerOnOrigin)
        {
            PlaceModel(modelRelPath, matMap, fallbackMat, unpackPrefab, centerOnOrigin, null, false, null);
        }

        public static GameObject PlaceModel(string modelRelPath,
                                            Dictionary<string, Material> matMap,
                                            Material fallbackMat,
                                            bool unpackPrefab, bool centerOnOrigin,
                                            Transform parent, bool preserveTransform,
                                            OneClickManifest manifest = null)
        {
            var prefab = AssetDatabase.LoadAssetAtPath<GameObject>(modelRelPath);
            if (prefab == null)
            {
                Debug.LogError($"[1Click] Could not load model at: {modelRelPath}");
                return null;
            }

            Scene scene = SceneManager.GetActiveScene();
            if (!scene.isLoaded)
            {
                Debug.LogWarning("[1Click] No active scene loaded — skipping placement.");
                return null;
            }

            GameObject instance = (GameObject)PrefabUtility.InstantiatePrefab(prefab, scene);
            if (instance == null)
            {
                instance = Object.Instantiate(prefab);
                instance.name = prefab.name;
            }

            Undo.RegisterCreatedObjectUndo(instance, "1Click: Place Model");

            if (parent != null)
                instance.transform.SetParent(parent, worldPositionStays: false);

            if (preserveTransform)
            {
                bool fbxIdentity = instance.transform.localPosition == Vector3.zero
                                && instance.transform.localRotation == Quaternion.identity;
                if (fbxIdentity)
                {
                    if (manifest?.position != null && manifest.position.Length >= 3)
                        instance.transform.localPosition = new Vector3(manifest.position[0], manifest.position[1], manifest.position[2]);
                    if (manifest?.rotation_euler != null && manifest.rotation_euler.Length >= 3)
                        instance.transform.localEulerAngles = new Vector3(manifest.rotation_euler[0], manifest.rotation_euler[1], manifest.rotation_euler[2]);
                    if (manifest?.scale != null && manifest.scale.Length >= 3)
                        instance.transform.localScale = new Vector3(manifest.scale[0], manifest.scale[1], manifest.scale[2]);
                }
            }
            else if (centerOnOrigin)
            {
                instance.transform.localPosition = Vector3.zero;
                instance.transform.localRotation = Quaternion.identity;
                instance.transform.localScale    = Vector3.one;
            }
            else if (parent == null)
            {
                var sv = SceneView.lastActiveSceneView;
                if (sv != null && sv.camera != null)
                {
                    Camera cam = sv.camera;
                    Vector3 offset = cam.transform.forward * 3f;
                    instance.transform.position = cam.transform.position + offset;
                }
            }

            if (unpackPrefab && PrefabUtility.IsPartOfPrefabInstance(instance))
            {
                PrefabUtility.UnpackPrefabInstance(
                    instance, PrefabUnpackMode.Completely, InteractionMode.UserAction);
                Debug.Log("[1Click] Prefab fully unpacked.");
            }

            int rendCount = AssignMaterials(instance, matMap, fallbackMat, unpackPrefab);
            Debug.Log($"[1Click] Material applied to {rendCount} renderer(s).");

            EditorSceneManager.MarkSceneDirty(scene);

            if (parent == null)
            {
                Selection.activeGameObject = instance;
                if (SceneView.lastActiveSceneView != null)
                    SceneView.lastActiveSceneView.FrameSelected();
            }

            Debug.Log($"[1Click] '{instance.name}' placed in scene '{scene.name}'.");
            return instance;
        }

        static int AssignMaterials(GameObject root, Dictionary<string, Material> matMap,
                                   Material fallbackMat, bool unpacked)
        {
            if ((matMap == null || matMap.Count == 0) && fallbackMat == null) return 0;

            int distinctCount = 0;
            if (matMap != null)
            {
                var distinct = new HashSet<Material>();
                foreach (var m in matMap.Values)
                    if (m != null) distinct.Add(m);
                distinctCount = distinct.Count;
            }

            int count = 0;
            foreach (var r in root.GetComponentsInChildren<Renderer>(true))
            {
                var src  = r.sharedMaterials;
                var mats = new Material[src.Length];
                for (int i = 0; i < mats.Length; i++)
                {
                    Material chosen = null;
                    if (src[i] != null && matMap != null)
                    {
                        if (!matMap.TryGetValue(src[i].name, out chosen))
                            matMap.TryGetValue(OneClickUtils.Sanitize(src[i].name), out chosen);
                    }
                    if (chosen == null && distinctCount <= 1)
                        chosen = fallbackMat;
                    mats[i] = chosen ?? src[i];
                }
                r.sharedMaterials = mats;
                if (!unpacked && PrefabUtility.IsPartOfPrefabInstance(r))
                    PrefabUtility.RecordPrefabInstancePropertyModifications(r);
                EditorUtility.SetDirty(r);
                count++;
            }
            return count;
        }
    }
}
#endif
