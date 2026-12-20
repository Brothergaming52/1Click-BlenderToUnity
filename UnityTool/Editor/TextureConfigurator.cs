// 1Click Unity 6 — Editor/TextureConfigurator.cs
// ================================================
// Sets correct TextureImporter settings for every texture
// that the Blender exporter produced, matched suffix-first by filename convention.

#if UNITY_EDITOR
using System;
using System.IO;
using UnityEditor;
using UnityEngine;

namespace OneClick
{
    internal readonly struct TexConfig
    {
        internal readonly string[]              KeywordSuffixes;
        internal readonly TextureImporterType   ImporterType;
        internal readonly bool                  SRgb;
        internal readonly TextureImporterFormat FormatHint;
        internal readonly bool                  AlphaIsTransparency;

        internal TexConfig(string[] kw, TextureImporterType t, bool srgb,
                           TextureImporterFormat fmt = TextureImporterFormat.Automatic,
                           bool alphaTransparency = false)
        {
            KeywordSuffixes     = kw;
            ImporterType        = t;
            SRgb                = srgb;
            FormatHint          = fmt;
            AlphaIsTransparency = alphaTransparency;
        }
    }

    public static class TextureConfigurator
    {
        static readonly TexConfig[] _rules =
        {
            new TexConfig(
                new[]{ "_detailnormal", "_detail_normal", "_detailnrm" },
                TextureImporterType.NormalMap,
                srgb: false,
                TextureImporterFormat.BC5),

            new TexConfig(
                new[]{ "_detailalbedo", "_detail_albedo" },
                TextureImporterType.Default,
                srgb: true,
                TextureImporterFormat.BC7),

            new TexConfig(
                new[]{ "_detailmask", "_detail_mask" },
                TextureImporterType.Default,
                srgb: false,
                TextureImporterFormat.BC4),

            new TexConfig(
                new[]{ "_coatmap", "_coat_map", "_clearcoatmap", "_clearcoat_map", "_clearcoat" },
                TextureImporterType.Default,
                srgb: false,
                TextureImporterFormat.BC7),

            new TexConfig(
                new[]{ "_normal_map", "_normalmap", "_normal", "_norm", "_nrm", "_nml", "_nor", "_n" },
                TextureImporterType.NormalMap,
                srgb: false,
                TextureImporterFormat.BC5),

            new TexConfig(
                new[]{ "_metallicsmoothness", "_metallic_smoothness",
                       "_metallicgloss", "_metallic_gloss" },
                TextureImporterType.Default,
                srgb: false,
                TextureImporterFormat.BC7),

            new TexConfig(
                new[]{ "_maskmap" },
                TextureImporterType.Default,
                srgb: false,
                TextureImporterFormat.BC7),

            new TexConfig(
                new[]{ "_mask_1", "_mask_2", "_mask_3", "_mask_4", "_mask", "_blend", "_factor" },
                TextureImporterType.Default,
                srgb: false,
                TextureImporterFormat.BC4),

            new TexConfig(
                new[]{ "_displacement", "_height", "_disp", "_bump", "_hgt" },
                TextureImporterType.Default,
                srgb: false,
                TextureImporterFormat.DXT1), // BC1: same 4 bpp as BC4, preserves .g for URP Lit ParallaxMapping and .r for LayeredLit

            new TexConfig(
                new[]{ "_ambient_occlusion", "_ambientocc", "_occlusion", "_occ", "_ao" },
                TextureImporterType.Default,
                srgb: false,
                TextureImporterFormat.DXT1), // BC1: same 4 bpp as BC4, preserves .g for URP Lit & OneClickLayeredLit SampleOcclusion

            new TexConfig(
                new[]{ "_roughness", "_rough", "_rgh" },
                TextureImporterType.Default,
                srgb: false,
                TextureImporterFormat.BC4),

            new TexConfig(
                new[]{ "_smoothness" },
                TextureImporterType.Default,
                srgb: false,
                TextureImporterFormat.BC4),

            new TexConfig(
                new[]{ "_emission", "_emissive", "_emit" },
                TextureImporterType.Default,
                srgb: true,
                TextureImporterFormat.BC7),

            new TexConfig(
                new[]{ "_specular", "_spec" },
                TextureImporterType.Default,
                srgb: true,
                TextureImporterFormat.BC7),

            new TexConfig(
                new[]{ "_opacity", "_alpha", "_transparency" },
                TextureImporterType.Default,
                srgb: false,
                TextureImporterFormat.BC4),

            new TexConfig(
                new[]{ "_albedo", "_basecolor", "_base_color", "_diffuse", "_diff",
                       "_basemap", "_color_map", "_colormap", "_color", "_col", "_base" },
                TextureImporterType.Default,
                srgb: true,
                TextureImporterFormat.BC7,
                alphaTransparency: true),
        };

        public static void ConfigureAll(string assetFolderRelPath, bool refreshAssetDatabase = true)
        {
            string[] guids = AssetDatabase.FindAssets("t:Texture2D", new[] { assetFolderRelPath });
            int changed = 0;
            AssetDatabase.StartAssetEditing();
            try
            {
                foreach (string guid in guids)
                {
                    string path = AssetDatabase.GUIDToAssetPath(guid);
                    if (Configure(path)) changed++;
                }
            }
            finally
            {
                AssetDatabase.StopAssetEditing();
            }
            if (changed > 0 && refreshAssetDatabase)
                AssetDatabase.Refresh();
            Debug.Log($"[1Click] TextureConfigurator: {changed}/{guids.Length} textures reconfigured.");
        }

        static TexConfig? MatchRule(string assetPath)
        {
            string stem = OneClickUtils.NormalizeFileStem(assetPath, out string trimmed);

            // Pass 1: exact trailing suffix match (prevents Rough_Concrete_Albedo matching _rough)
            foreach (var rule in _rules)
                if (OneClickUtils.MatchesTokens(stem, trimmed, rule.KeywordSuffixes))
                    return rule;

            // Pass 2: general substring fallback
            foreach (var rule in _rules)
                if (OneClickUtils.MatchesTokensFallback(stem, rule.KeywordSuffixes))
                    return rule;

            return null;
        }

        static bool Configure(string assetPath)
        {
            var imp = AssetImporter.GetAtPath(assetPath) as TextureImporter;
            if (imp == null) return false;

            TexConfig? matched = MatchRule(assetPath);
            if (!matched.HasValue) return false;

            TexConfig cfg = matched.Value;
            bool dirty = false;

            if (imp.textureType != cfg.ImporterType)
            {
                imp.textureType = cfg.ImporterType;
                dirty = true;
            }
            if (cfg.ImporterType == TextureImporterType.Default && imp.sRGBTexture != cfg.SRgb)
            {
                imp.sRGBTexture = cfg.SRgb;
                dirty = true;
            }

            // Preserve alpha transparency on cutout/transparent Albedo PNGs, never on packed data maps
            if (cfg.ImporterType == TextureImporterType.Default)
            {
                bool targetAlpha = cfg.AlphaIsTransparency && imp.DoesSourceTextureHaveAlpha();
                if (imp.alphaIsTransparency != targetAlpha)
                {
                    imp.alphaIsTransparency = targetAlpha;
                    dirty = true;
                }
            }

            // Automatically bump maxTextureSize when source is 4K or 8K
            if (OneClickUtils.TryGetSourceTextureSize(imp, out int srcW, out int srcH))
            {
                int maxDim = Math.Max(srcW, srcH);
                int desiredCap = maxDim > 4096 ? 8192 : (maxDim > 2048 ? 4096 : 2048);
                if (imp.maxTextureSize < desiredCap)
                {
                    imp.maxTextureSize = desiredCap;
                    dirty = true;
                }
            }

            TextureImporterCompression targetComp = cfg.FormatHint == TextureImporterFormat.BC7
                ? TextureImporterCompression.CompressedHQ
                : TextureImporterCompression.Compressed;
            if (imp.textureCompression != targetComp)
            {
                imp.textureCompression = targetComp;
                dirty = true;
            }

            if (dirty)
            {
                imp.SaveAndReimport();
                Debug.Log($"[1Click] Configured '{Path.GetFileName(assetPath)}' " +
                          $"type={cfg.ImporterType} sRGB={cfg.SRgb} max={imp.maxTextureSize}");
            }
            return dirty;
        }
    }
}
#endif
