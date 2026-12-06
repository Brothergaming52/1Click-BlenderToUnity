// 1Click Unity 6 — Editor/OneClickManifest.cs
// =============================================
// Shared manifest DTO (parsed via Unity JsonUtility), naming utilities,
// suffix-first channel parsing, and safe Reflection helpers for URP/UnityEditor.

#if UNITY_EDITOR
using System;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using System.Text;
using UnityEditor;
using UnityEngine;

namespace OneClick
{
    [Serializable]
    public class OneClickOrthogonalChannels
    {
        public int albedo = 1;
        public int normal = 1;
        public int smoothness = 1;
        public int metallic = 1;
    }

    [Serializable]
    public class OneClickLayerInfo
    {
        public int      index;
        public string   name;
        public string   prefix;
        public float[]  uv_scale;
        public float[]  uv_offset;
        public float[]  uv_pan_speed;
        public float    metallic;
        public float    smoothness;
        public float[]  base_color;
        public bool     triplanar;
        public string   height_map;
        public string[] textures;
    }

    [Serializable]
    public class OneClickMaterialDetail
    {
        public string   name;
        public string   safe_name;
        public string   alpha_mode;
        public float    metallic;
        public float    smoothness;
        public float[]  base_color;
        public string   mask_map;
        public string[] masks;
        public string   mask_mode;
        public OneClickOrthogonalChannels orthogonal_channels;
        public bool     height_blend;
        public bool     triplanar;
        public float    triplanar_blend;
        public bool     slope_mask;
        public bool     vertex_color_mask;
        public bool     has_clearcoat;
        public string   coat_map;
        public float    coat_mask;
        public float    coat_smoothness;
        public string   detail_albedo;
        public string   detail_normal;
        public float    detail_scale;
        public bool     has_uv_animation;
        public float[]  uv_pan_speed;
        public float[]  normal2_pan_speed;
        public float[]  normal2_uv_scale;
        public bool     has_depth_intersection;
        public float    intersection_distance;
        public int[]    flipbook_grid;
        public float    flipbook_fps;
        public bool     needs_shader_graph;
        public string   udim_mode;
        public int[]    udim_tiles;
        public string[] textures;
        public OneClickLayerInfo[] layers;
    }

    [Serializable]
    public class OneClickManifest
    {
        public string   material;
        public string[] materials;
        public string   @object;
        public string   fbx;
        public string   blender;
        public string   export_mode;
        public string   alpha_mode;
        public string[] channels_found;
        public string[] unity_textures;
        public string   mask_map;
        public string[] masks;
        public string   mask_mode;
        public OneClickOrthogonalChannels orthogonal_channels;
        public bool     height_blend;
        public bool     triplanar;
        public float    triplanar_blend;
        public bool     slope_mask;
        public bool     vertex_color_mask;
        public bool     has_clearcoat;
        public string   coat_map;
        public float    coat_mask;
        public float    coat_smoothness;
        public string   detail_albedo;
        public string   detail_normal;
        public float    detail_scale;
        public bool     has_uv_animation;
        public float[]  uv_pan_speed;
        public float[]  normal2_pan_speed;
        public float[]  normal2_uv_scale;
        public bool     has_depth_intersection;
        public float    intersection_distance;
        public int[]    flipbook_grid;
        public float    flipbook_fps;
        public bool     needs_shader_graph;
        public string   udim_mode;
        public int[]    udim_tiles;
        public string   parent_name;
        public float[]  position;
        public float[]  rotation_euler;
        public float[]  scale;
        public OneClickLayerInfo[]      layers;
        public OneClickMaterialDetail[] material_details;
        public string[] files;
    }

    public static class OneClickUtils
    {
        static readonly string[] _resTokens =
            { "1k", "2k", "4k", "8k", "512", "1024", "2048", "4096", "8192" };

        /// <summary>Sanitize identifiers identically to Python unity_material_exporter.sanitize.</summary>
        public static string Sanitize(string s)
        {
            if (string.IsNullOrEmpty(s)) return "";
            var sb = new StringBuilder(s.Length);
            bool prevUnderscore = false;
            foreach (char c in s)
            {
                char mapped = (char.IsLetterOrDigit(c) || c == '_' || c == '-') ? c : '_';
                if (mapped == '_')
                {
                    if (prevUnderscore) continue;
                    prevUnderscore = true;
                }
                else
                {
                    prevUnderscore = false;
                }
                sb.Append(mapped);
            }
            return sb.ToString().Trim('_');
        }

        public static string NormalizeAssetsRoot(string root)
        {
            string rel = (root ?? "Assets/1Click_Imports").Replace('\\', '/').Trim('/');
            if (string.IsNullOrEmpty(rel))
                return "Assets/1Click_Imports";
            if (!rel.Equals("Assets", StringComparison.OrdinalIgnoreCase) &&
                !rel.StartsWith("Assets/", StringComparison.OrdinalIgnoreCase))
            {
                rel = "Assets/" + rel;
            }
            return rel.TrimEnd('/');
        }

        public static string FindManifestPath(string folder, string modelPath = null)
        {
            if (string.IsNullOrEmpty(folder) || !Directory.Exists(folder))
                return null;
            string[] jsons = Directory.GetFiles(folder, "*_manifest.json");
            if (jsons.Length == 0) return null;
            if (jsons.Length == 1 || string.IsNullOrEmpty(modelPath))
                return jsons[0];

            string fbxName = Path.GetFileName(modelPath);
            string stem = Path.GetFileNameWithoutExtension(modelPath);
            foreach (string jp in jsons)
            {
                var m = LoadManifestFromFile(jp);
                if (m == null) continue;
                if (!string.IsNullOrEmpty(m.fbx) &&
                    m.fbx.Equals(fbxName, StringComparison.OrdinalIgnoreCase))
                    return jp;
                if (!string.IsNullOrEmpty(m.@object) &&
                    Sanitize(m.@object).Equals(Sanitize(stem), StringComparison.OrdinalIgnoreCase))
                    return jp;
            }
            return jsons[0];
        }

        public static OneClickManifest LoadManifest(string folder, string modelPath = null)
        {
            string jp = FindManifestPath(folder, modelPath);
            return string.IsNullOrEmpty(jp) ? null : LoadManifestFromFile(jp);
        }

        public static OneClickManifest LoadManifestFromFile(string jsonPath)
        {
            if (string.IsNullOrEmpty(jsonPath) || !File.Exists(jsonPath)) return null;
            try
            {
                string raw = File.ReadAllText(jsonPath);
                if (string.IsNullOrWhiteSpace(raw)) return null;
                return JsonUtility.FromJson<OneClickManifest>(raw);
            }
            catch (Exception e)
            {
                Debug.LogWarning($"[1Click] Failed to parse manifest '{jsonPath}': {e.Message}");
                return null;
            }
        }

        /// <summary>Normalize filename stem (lowercase, dashes/spaces -> underscores, strips UDIM tile and trailing res).</summary>
        public static string NormalizeFileStem(string assetPath, out string trimmedStem)
        {
            string noExt = Path.GetFileNameWithoutExtension(assetPath) ?? "";
            int dot = noExt.LastIndexOf('.');
            if (dot > 0 && noExt.Length - dot - 1 == 4)
            {
                bool allDigits = true;
                for (int i = dot + 1; i < noExt.Length; i++)
                {
                    if (!char.IsDigit(noExt[i])) { allDigits = false; break; }
                }
                if (allDigits) noExt = noExt.Substring(0, dot);
            }
            string raw = noExt.ToLowerInvariant()
                              .Replace(' ', '_')
                              .Replace('-', '_');
            string stem = "_" + raw;
            var parts = new List<string>(stem.Split('_'));
            while (parts.Count > 2 && Array.IndexOf(_resTokens, parts[parts.Count - 1]) >= 0)
                parts.RemoveAt(parts.Count - 1);
            trimmedStem = string.Join("_", parts);
            return stem;
        }

        public static bool MatchesTokens(string stem, string trimmedStem, string[] suffixTokens)
        {
            // 1) Exact suffix match first (prevents Rough_Concrete_Albedo matching _rough)
            foreach (string tok in suffixTokens)
            {
                string cleanTok = tok.TrimEnd('_');
                if (trimmedStem.EndsWith(cleanTok, StringComparison.Ordinal) ||
                    stem.EndsWith(cleanTok, StringComparison.Ordinal))
                    return true;
            }
            return false;
        }

        public static bool MatchesTokensFallback(string stem, string[] suffixTokens)
        {
            string bounded = stem + "_";
            foreach (string tok in suffixTokens)
            {
                string withTrailing = tok.EndsWith("_", StringComparison.Ordinal) ? tok : (tok + "_");
                if (bounded.Contains(withTrailing))
                    return true;
            }
            return false;
        }

        public static void SetKeyword(Material mat, string keyword, bool enabled)
        {
            if (mat == null || string.IsNullOrEmpty(keyword)) return;
            if (enabled) mat.EnableKeyword(keyword);
            else         mat.DisableKeyword(keyword);
        }

        /// <summary>Uses Reflection on TextureImporter.GetSourceTextureWidthAndHeight if present.</summary>
        public static bool TryGetSourceTextureSize(TextureImporter imp, out int width, out int height)
        {
            width = 0; height = 0;
            if (imp == null) return false;
            try
            {
                var mi = typeof(TextureImporter).GetMethod(
                    "GetSourceTextureWidthAndHeight",
                    BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic);
                if (mi == null) return false;
                object[] args = { 0, 0 };
                mi.Invoke(imp, args);
                width  = (int)args[0];
                height = (int)args[1];
                return width > 0 && height > 0;
            }
            catch
            {
                return false;
            }
        }

        /// <summary>Uses Reflection to sync URP shader GUI keywords/render state if URP Editor assembly is loaded.</summary>
        public static void SyncUrpShaderKeywords(Material mat)
        {
            if (mat == null || mat.shader == null) return;
            try
            {
                Type baseGui = Type.GetType("UnityEditor.BaseShaderGUI, Unity.RenderPipelines.Universal.Editor")
                            ?? Type.GetType("UnityEditor.Rendering.Universal.ShaderGUI.LitShader, Unity.RenderPipelines.Universal.Editor");
                if (baseGui == null) return;
                MethodInfo mi = baseGui.GetMethod(
                    "SetMaterialKeywords",
                    BindingFlags.Static | BindingFlags.Public | BindingFlags.NonPublic,
                    null,
                    new[] { typeof(Material), typeof(Action<Material>), typeof(Action<Material>) },
                    null);
                if (mi != null)
                    mi.Invoke(null, new object[] { mat, null, null });
            }
            catch
            {
                // Ignore if URP version has different signature; MaterialBuilder sets explicit keywords anyway.
            }
        }
    }
}
#endif
