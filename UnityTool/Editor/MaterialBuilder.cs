// 1Click Unity 6 — Editor/MaterialBuilder.cs
// ===========================================
// Creates or updates URP Lit and 1Click/URP Layered Lit materials from manifest + texture naming.
// Supports: Albedo (+Alpha), Normal, MetallicSmoothness, Occlusion, Emission,
//           Height/Parallax, Specular, Opacity/Alpha, and 1-4 layer MaskMaps.

#if UNITY_EDITOR
using System;
using System.Collections.Generic;
using System.IO;
using UnityEditor;
using UnityEngine;
using UnityEngine.Rendering;

namespace OneClick
{
    internal readonly struct SlotRule
    {
        internal readonly string   ShaderProp;
        internal readonly string[] Keywords;
        internal readonly string[] FileTokens;
        internal SlotRule(string prop, string[] kw, string[] tokens)
        {
            ShaderProp = prop;
            Keywords   = kw;
            FileTokens = tokens;
        }
    }

    public static class MaterialBuilder
    {
        static readonly SlotRule[] _slots =
        {
            new SlotRule("_BaseMap",
                Array.Empty<string>(),
                new[]{ "_albedo","_basecolor","_base_color","_diffuse","_diff",
                       "_basemap","_color_map","_colormap","_color","_col","_base" }),

            new SlotRule("_BumpMap",
                new[]{ "_NORMALMAP" },
                new[]{ "_normal_map","_normalmap","_normal","_norm","_nrm","_nml","_nor","_n" }),

            new SlotRule("_MetallicGlossMap",
                new[]{ "_METALLICSPECGLOSSMAP" },
                new[]{ "_metallicsmoothness","_metallic_smoothness",
                       "_metallicgloss","_metallic_gloss" }),

            new SlotRule("_OcclusionMap",
                new[]{ "_OCCLUSIONMAP" },
                new[]{ "_ambient_occlusion","_ambientocc","_occlusion","_occ","_ao" }),

            new SlotRule("_EmissionMap",
                new[]{ "_EMISSION" },
                new[]{ "_emission","_emissive","_emit" }),

            new SlotRule("_ParallaxMap",
                new[]{ "_PARALLAXMAP" },
                new[]{ "_displacement","_height","_disp","_bump","_hgt" }),

            new SlotRule("_SpecGlossMap",
                Array.Empty<string>(),
                new[]{ "_specular","_spec" }),
        };

        static readonly string[] _allManageableKeywords =
        {
            "_NORMALMAP", "_METALLICSPECGLOSSMAP", "_METALLICGLOSSMAP",
            "_OCCLUSIONMAP", "_EMISSION", "_PARALLAXMAP", "_SPECULAR_SETUP",
            "_ALPHATEST_ON", "_SURFACE_TYPE_TRANSPARENT", "_ALPHABLEND_ON",
            "_DETAIL_MULX2", "_DETAIL_SCALED", "_CLEARCOAT", "_CLEARCOATMAP",
            "_MASKMAP", "_SEPARATE_MASKS", "_HEIGHTBLEND",
            "_TRIPLANAR", "_SLOPE_MASK", "_VERTEX_COLOR_MASK",
        };

        static readonly string[] _allManageableTexProps =
        {
            "_BaseMap", "_MainTex", "_BumpMap", "_MetallicGlossMap",
            "_OcclusionMap", "_EmissionMap", "_ParallaxMap", "_SpecGlossMap",
            "_DetailMask", "_DetailAlbedoMap", "_DetailNormalMap", "_ClearCoatMap",
        };

        public static Material BuildMaterial(string matName, string assetFolderRel,
                                             string modelRelPath = null,
                                             bool saveAssets = true,
                                             bool preferLayered = false,
                                             bool generateShaderGraph = true)
        {
            var manifest = OneClickUtils.LoadManifest(assetFolderRel, modelRelPath);
            OneClickMaterialDetail detail = FindMaterialDetail(manifest, matName);

            bool hasLayeredData = HasLayeredData(manifest, detail);
            Material standardMat = BuildSingleUrpMaterial(
                matName, assetFolderRel, manifest, detail, saveAssets: false, skipIfEmpty: hasLayeredData);

            Material layeredMat = null;

            if (hasLayeredData)
            {
                layeredMat = BuildLayeredMaterial(
                    matName, assetFolderRel, manifest, detail, saveAssets: false);
            }

            // Persist standard/layered .mat assets to disk BEFORE importing a generated .shadergraph
            // so AssetDatabase.ImportAsset(..., ForceUpdate) never discards unsaved Material properties.
            if (standardMat != null || layeredMat != null)
                AssetDatabase.SaveAssets();

            Material sgMat = null;
            bool wantsSg = generateShaderGraph && WantsShaderGraph(manifest, detail);
            if (wantsSg && OneClickShaderGraphBuilder.IsShaderGraphAvailable())
            {
                sgMat = TryBuildShaderGraphMaterial(matName, assetFolderRel, manifest, detail, standardMat, layeredMat);
            }

            if (saveAssets || sgMat != null)
                AssetDatabase.SaveAssets();

            if (sgMat != null && ShouldPreferShaderGraph(manifest, detail, hasLayeredData))
                return sgMat;

            bool useLayered = layeredMat != null && ShouldPreferLayered(manifest, preferLayered, hasLayeredData);
            return useLayered ? layeredMat : (sgMat != null ? sgMat : standardMat);
        }

        static Material BuildSingleUrpMaterial(
            string matName, string assetFolderRel,
            OneClickManifest manifest, OneClickMaterialDetail detail,
            bool saveAssets, bool skipIfEmpty = false)
        {
            string safe    = OneClickUtils.Sanitize(matName);
            if (string.IsNullOrEmpty(safe)) safe = "Material";
            string matPath = $"{assetFolderRel}/{safe}_Material.mat";

            var folderTexByName = GatherTexturesByFilename(assetFolderRel);
            var folderTex       = GatherTextures(assetFolderRel);
            // Only fall back to unprefixed folder textures when this material is the ONLY material in the project/manifest
            bool allowUnprefixed = manifest == null || manifest.materials == null || manifest.materials.Length <= 1;
            string prefix = "_" + safe.ToLowerInvariant() + "_";

            string coatFile = !string.IsNullOrEmpty(detail?.coat_map) ? detail.coat_map : manifest?.coat_map;
            Texture2D coatTex = null;
            if (!string.IsNullOrEmpty(coatFile))
                folderTexByName.TryGetValue(coatFile.ToLowerInvariant(), out coatTex);
            if (coatTex == null)
                coatTex = FindTextureForPrefix(folderTex, new[]{ "_coatmap","_coat_map","_clearcoatmap","_clearcoat_map","_clearcoat" }, prefix, allowUnprefixed, excludeLayers: true);

            bool wantsClearCoat = coatTex != null
                               || (detail != null && detail.has_clearcoat)
                               || (detail == null && manifest != null && manifest.has_clearcoat);

            if (skipIfEmpty && coatTex == null)
            {
                bool anySingleTex = false;
                foreach (var rule in _slots)
                {
                    if (FindTextureForPrefix(folderTex, rule.FileTokens, prefix, allowUnprefixed, excludeLayers: true) != null)
                    {
                        anySingleTex = true;
                        break;
                    }
                }
                if (!anySingleTex)
                    return null;
            }

            Shader shader = null;
            if (wantsClearCoat)
                shader = Shader.Find("Universal Render Pipeline/Complex Lit");
            if (shader == null)
                shader = Shader.Find("Universal Render Pipeline/Lit")
                      ?? Shader.Find("Lit")
                      ?? Shader.Find("Standard");
            if (shader == null)
                throw new Exception("No usable shader found. Ensure URP is installed via Package Manager.");

            bool isBuiltinStandard = shader.name == "Standard";
            Material mat = LoadOrCreateMaterial(matPath, shader);
            ResetMaterialState(mat);

            bool hasMetallicGloss = false;
            bool hasSpecGloss     = false;

            foreach (var rule in _slots)
            {
                Texture2D tex = FindTextureForPrefix(folderTex, rule.FileTokens, prefix, allowUnprefixed, excludeLayers: true);
                if (tex == null) continue;

                string prop = (isBuiltinStandard && rule.ShaderProp == "_BaseMap") ? "_MainTex" : rule.ShaderProp;
                if (!mat.HasProperty(prop)) continue;

                mat.SetTexture(prop, tex);
                if (isBuiltinStandard && rule.ShaderProp == "_MetallicGlossMap")
                    mat.EnableKeyword("_METALLICGLOSSMAP");
                else
                    foreach (string kw in rule.Keywords) mat.EnableKeyword(kw);

                if (rule.ShaderProp == "_MetallicGlossMap") hasMetallicGloss = true;
                if (rule.ShaderProp == "_SpecGlossMap")     hasSpecGloss     = true;

                if (rule.ShaderProp == "_ParallaxMap" && mat.HasProperty("_Parallax"))
                    mat.SetFloat("_Parallax", 0.02f);

                if (rule.ShaderProp == "_EmissionMap")
                {
                    mat.globalIlluminationFlags = MaterialGlobalIlluminationFlags.BakedEmissive;
                    if (mat.HasProperty("_EmissionColor"))
                        mat.SetColor("_EmissionColor", Color.white);
                }

                Debug.Log($"[1Click] {mat.name}: {prop} ← {tex.name}");
            }

            // Apply scalar BSDF defaults when present in manifest
            if (detail != null)
            {
                if (detail.base_color != null && detail.base_color.Length >= 3)
                {
                    Color c = new Color(
                        detail.base_color[0], detail.base_color[1], detail.base_color[2],
                        detail.base_color.Length > 3 ? detail.base_color[3] : 1f);
                    if (mat.HasProperty("_BaseColor")) mat.SetColor("_BaseColor", c);
                    if (mat.HasProperty("_Color"))     mat.SetColor("_Color", c);
                }
                if (!hasMetallicGloss && mat.HasProperty("_Metallic"))
                    mat.SetFloat("_Metallic", detail.metallic);
                if (!hasMetallicGloss)
                {
                    if (mat.HasProperty("_Smoothness")) mat.SetFloat("_Smoothness", detail.smoothness);
                    if (mat.HasProperty("_Glossiness")) mat.SetFloat("_Glossiness", detail.smoothness);
                }
            }

            if (hasMetallicGloss)
            {
                if (mat.HasProperty("_Smoothness"))   mat.SetFloat("_Smoothness", 1.0f);
                if (mat.HasProperty("_Glossiness"))   mat.SetFloat("_Glossiness", 1.0f);
                if (mat.HasProperty("_GlossMapScale")) mat.SetFloat("_GlossMapScale", 1.0f);
            }
            else
            {
                Texture2D smoothTex = FindTextureForPrefix(folderTex, new[]{ "_smoothness" }, prefix, allowUnprefixed, excludeLayers: true);
                if (smoothTex != null)
                    Debug.LogWarning($"[1Click] Found standalone smoothness '{smoothTex.name}', " +
                                     "but URP Lit expects smoothness in _MetallicGlossMap alpha.");
            }

            // Specular vs Metallic workflow
            if (hasSpecGloss && !hasMetallicGloss)
            {
                if (mat.HasProperty("_WorkflowMode")) mat.SetFloat("_WorkflowMode", 0f);
                mat.EnableKeyword("_SPECULAR_SETUP");
                mat.EnableKeyword("_METALLICSPECGLOSSMAP");
                if (mat.HasProperty("_Smoothness")) mat.SetFloat("_Smoothness", 1.0f);
            }
            else
            {
                if (mat.HasProperty("_SmoothnessTextureChannel")) mat.SetFloat("_SmoothnessTextureChannel", 0f);
                if (mat.HasProperty("_WorkflowMode"))             mat.SetFloat("_WorkflowMode", 1f);
            }

            // Alpha / Opacity handling
            Texture2D opacityTex = FindTextureForPrefix(folderTex, new[]{ "_opacity", "_alpha", "_transparency" }, prefix, allowUnprefixed, excludeLayers: true);
            string alphaMode = detail?.alpha_mode ?? manifest?.alpha_mode ?? "opaque";
            if (alphaMode == "opaque" && opacityTex != null)
                alphaMode = "cutout";
            ApplyAlphaMode(mat, alphaMode, isBuiltinStandard);

            // Chained Procedural Bump -> Detail Normal / Detail Albedo (_DETAIL_SCALED)
            string dNormFile = !string.IsNullOrEmpty(detail?.detail_normal) ? detail.detail_normal : manifest?.detail_normal;
            string dAlbFile  = !string.IsNullOrEmpty(detail?.detail_albedo) ? detail.detail_albedo : manifest?.detail_albedo;
            Texture2D detailNormTex = (!string.IsNullOrEmpty(dNormFile) && folderTexByName.TryGetValue(dNormFile.ToLowerInvariant(), out var dnFound))
                ? dnFound
                : FindTextureForPrefix(folderTex, new[]{ "_detailnormal","_detail_normal","_detailnrm" }, prefix, allowUnprefixed, excludeLayers: true, excludeDetail: false);
            Texture2D detailAlbTex = (!string.IsNullOrEmpty(dAlbFile) && folderTexByName.TryGetValue(dAlbFile.ToLowerInvariant(), out var daFound))
                ? daFound
                : FindTextureForPrefix(folderTex, new[]{ "_detailalbedo","_detail_albedo" }, prefix, allowUnprefixed, excludeLayers: true, excludeDetail: false);
            Texture2D detailMaskTex = FindTextureForPrefix(folderTex, new[]{ "_detailmask","_detail_mask" }, prefix, allowUnprefixed, excludeLayers: true, excludeDetail: false);

            if (!isBuiltinStandard && (detailNormTex != null || detailAlbTex != null))
            {
                if (detailNormTex != null && mat.HasProperty("_DetailNormalMap"))
                {
                    mat.SetTexture("_DetailNormalMap", detailNormTex);
                    if (mat.HasProperty("_DetailNormalMapScale")) mat.SetFloat("_DetailNormalMapScale", 1.0f);
                }
                if (detailAlbTex != null && mat.HasProperty("_DetailAlbedoMap"))
                {
                    mat.SetTexture("_DetailAlbedoMap", detailAlbTex);
                    if (mat.HasProperty("_DetailAlbedoMapScale")) mat.SetFloat("_DetailAlbedoMapScale", 1.0f);
                }
                if (detailMaskTex != null && mat.HasProperty("_DetailMask"))
                    mat.SetTexture("_DetailMask", detailMaskTex);

                float ds = detail != null && detail.detail_scale > 0f
                    ? detail.detail_scale
                    : (manifest != null && manifest.detail_scale > 0f ? manifest.detail_scale : 1f);
                if (mat.HasProperty("_DetailAlbedoMap"))
                    mat.SetTextureScale("_DetailAlbedoMap", new Vector2(ds, ds));
                mat.EnableKeyword("_DETAIL_SCALED");
                Debug.Log($"[1Click] {mat.name}: Detail Maps wired (scale={ds:F2})");
            }

            // URP Complex Lit Clear Coat (R=CoatMask, G=CoatSmoothness)
            if (!isBuiltinStandard && wantsClearCoat)
            {
                if (mat.HasProperty("_ClearCoat")) mat.SetFloat("_ClearCoat", 1.0f);
                float coatMaskVal = detail != null ? detail.coat_mask : (manifest != null ? manifest.coat_mask : 1.0f);
                float coatSmVal   = detail != null ? detail.coat_smoothness : (manifest != null ? manifest.coat_smoothness : 0.97f);
                if (coatTex != null && mat.HasProperty("_ClearCoatMap"))
                {
                    mat.SetTexture("_ClearCoatMap", coatTex);
                    if (mat.HasProperty("_ClearCoatMask"))       mat.SetFloat("_ClearCoatMask", 1.0f);
                    if (mat.HasProperty("_ClearCoatSmoothness")) mat.SetFloat("_ClearCoatSmoothness", 1.0f);
                    mat.EnableKeyword("_CLEARCOATMAP");
                    mat.DisableKeyword("_CLEARCOAT");
                }
                else
                {
                    if (mat.HasProperty("_ClearCoatMask"))       mat.SetFloat("_ClearCoatMask", Math.Max(0.01f, coatMaskVal));
                    if (mat.HasProperty("_ClearCoatSmoothness")) mat.SetFloat("_ClearCoatSmoothness", coatSmVal);
                    mat.EnableKeyword("_CLEARCOAT");
                    mat.DisableKeyword("_CLEARCOATMAP");
                }
                Debug.Log($"[1Click] {mat.name}: Clear Coat wired via {shader.name}");
            }

            if (!isBuiltinStandard)
                OneClickUtils.SyncUrpShaderKeywords(mat);

            EditorUtility.SetDirty(mat);
            if (saveAssets)
                AssetDatabase.SaveAssets();

            Debug.Log($"[1Click] Material '{mat.name}' saved → {matPath}");
            return mat;
        }

        public static Material BuildLayeredMaterial(
            string matName, string assetFolderRel,
            OneClickManifest manifest, OneClickMaterialDetail detail,
            bool saveAssets = true)
        {
            Shader layeredShader = Shader.Find("1Click/URP Layered Lit");
            if (layeredShader == null)
            {
                Debug.LogWarning("[1Click] Shader '1Click/URP Layered Lit' not found — skipping layered material build.");
                return null;
            }

            string safe    = OneClickUtils.Sanitize(matName);
            if (string.IsNullOrEmpty(safe)) safe = "Material";
            string matPath = $"{assetFolderRel}/{safe}_Layered.mat";

            Material mat = LoadOrCreateMaterial(matPath, layeredShader);
            ResetMaterialState(mat);

            var folderTexByName = GatherTexturesByFilename(assetFolderRel);
            var folderTex       = GatherTextures(assetFolderRel);

            var layers = detail != null ? detail.layers : manifest?.layers;
            int layerCount = layers != null ? Math.Min(4, layers.Length) : 1;
            mat.SetFloat("_LayerCount", Math.Max(1, layerCount));

            // MaskMap & optional individual Mask_1..3
            bool allowUnprefixed = manifest == null || manifest.materials == null || manifest.materials.Length <= 1;
            string maskMapFile = detail != null ? detail.mask_map : manifest?.mask_map;
            Texture2D maskMapTex = null;
            if (!string.IsNullOrEmpty(maskMapFile))
                folderTexByName.TryGetValue(maskMapFile.ToLowerInvariant(), out maskMapTex);
            if (maskMapTex == null)
                maskMapTex = FindTextureForPrefix(folderTex, new[]{ "_maskmap" }, "_" + safe.ToLowerInvariant() + "_", allowUnprefixed: allowUnprefixed, excludeLayers: false);

            if (maskMapTex != null)
            {
                mat.SetTexture("_MaskMap", maskMapTex);
                mat.EnableKeyword("_MASKMAP");
                mat.SetFloat("_UseMaskMap", 1f);
            }
            else
            {
                mat.SetFloat("_UseMaskMap", 0f);
                string[] sepNames = detail != null ? detail.masks : manifest?.masks;
                if (sepNames != null && sepNames.Length > 0)
                {
                    bool anySep = false;
                    for (int m = 0; m < Math.Min(3, sepNames.Length); m++)
                    {
                        if (!string.IsNullOrEmpty(sepNames[m]) &&
                            folderTexByName.TryGetValue(sepNames[m].ToLowerInvariant(), out var mTex))
                        {
                            mat.SetTexture($"_Mask{m + 1}", mTex);
                            anySep = true;
                        }
                    }
                    if (anySep)
                    {
                        mat.EnableKeyword("_SEPARATE_MASKS");
                        mat.SetFloat("_UseSeparateMasks", 1f);
                    }
                }
            }

            bool anyNormal = false, anyMetallic = false, anyOcclusion = false, anyEmission = false, anyLayerHeight = false;
            if (layers != null && layers.Length > 0)
            {
                for (int i = 0; i < layerCount; i++)
                {
                    var layer = layers[i];
                    string lPrefix = "_" + OneClickUtils.Sanitize(layer.prefix).ToLowerInvariant() + "_";
                    string propPrefix = i == 0 ? "_" : $"_Layer{i}_";

                    string baseProp   = i == 0 ? "_BaseMap" : $"{propPrefix}BaseMap";
                    string colProp    = i == 0 ? "_BaseColor" : $"{propPrefix}BaseColor";
                    string nrmProp    = i == 0 ? "_BumpMap" : $"{propPrefix}BumpMap";
                    string msProp     = i == 0 ? "_MetallicGlossMap" : $"{propPrefix}MetallicGlossMap";
                    string hgtProp    = i == 0 ? "_ParallaxMap" : $"{propPrefix}ParallaxMap";
                    string occProp    = i == 0 ? "_OcclusionMap" : $"{propPrefix}OcclusionMap";
                    string smProp     = i == 0 ? "_Smoothness" : $"{propPrefix}Smoothness";
                    string metProp    = i == 0 ? "_Metallic" : $"{propPrefix}Metallic";

                    Texture2D alb = FindLayerTex(layer, folderTexByName, folderTex, lPrefix, _slots[0].FileTokens);
                    Texture2D nrm = FindLayerTex(layer, folderTexByName, folderTex, lPrefix, _slots[1].FileTokens);
                    Texture2D ms  = FindLayerTex(layer, folderTexByName, folderTex, lPrefix, _slots[2].FileTokens);
                    Texture2D occ = FindLayerTex(layer, folderTexByName, folderTex, lPrefix, _slots[3].FileTokens);
                    Texture2D hgt = null;
                    if (!string.IsNullOrEmpty(layer.height_map))
                        folderTexByName.TryGetValue(layer.height_map.ToLowerInvariant(), out hgt);
                    if (hgt == null)
                        hgt = FindLayerTex(layer, folderTexByName, folderTex, lPrefix, _slots[5].FileTokens);

                    if (alb != null && mat.HasProperty(baseProp)) mat.SetTexture(baseProp, alb);
                    if (nrm != null && mat.HasProperty(nrmProp))  { mat.SetTexture(nrmProp, nrm); anyNormal = true; }
                    if (ms  != null && mat.HasProperty(msProp))   { mat.SetTexture(msProp, ms);   anyMetallic = true; }
                    if (occ != null && mat.HasProperty(occProp))  { mat.SetTexture(occProp, occ); anyOcclusion = true; }
                    if (hgt != null && mat.HasProperty(hgtProp))
                    {
                        mat.SetTexture(hgtProp, hgt);
                        anyLayerHeight = true;
                        if (i == 0)
                        {
                            mat.SetFloat("_Parallax", 0.02f);
                            mat.EnableKeyword("_PARALLAXMAP");
                        }
                    }

                    if (i == 0)
                    {
                        Texture2D emi = FindLayerTex(layer, folderTexByName, folderTex, lPrefix, _slots[4].FileTokens);
                        if (emi != null)
                        {
                            mat.SetTexture("_EmissionMap", emi);
                            mat.SetColor("_EmissionColor", Color.white);
                            anyEmission = true;
                        }
                    }

                    if (layer.uv_scale != null && layer.uv_scale.Length >= 2)
                        mat.SetTextureScale(baseProp, new Vector2(layer.uv_scale[0], layer.uv_scale[1]));
                    if (layer.uv_offset != null && layer.uv_offset.Length >= 2)
                        mat.SetTextureOffset(baseProp, new Vector2(layer.uv_offset[0], layer.uv_offset[1]));

                    if (mat.HasProperty(smProp))  mat.SetFloat(smProp, ms != null ? 1.0f : layer.smoothness);
                    if (mat.HasProperty(metProp)) mat.SetFloat(metProp, layer.metallic);
                    if (mat.HasProperty(colProp)) mat.SetColor(colProp, Color.white);
                }
            }

            OneClickUtils.SetKeyword(mat, "_NORMALMAP", anyNormal);
            mat.SetFloat("_UseNormalMap", anyNormal ? 1f : 0f);
            OneClickUtils.SetKeyword(mat, "_METALLICSPECGLOSSMAP", anyMetallic);
            mat.SetFloat("_UseMetallicMap", anyMetallic ? 1f : 0f);
            OneClickUtils.SetKeyword(mat, "_OCCLUSIONMAP", anyOcclusion);
            mat.SetFloat("_UseOcclusionMap", anyOcclusion ? 1f : 0f);
            OneClickUtils.SetKeyword(mat, "_EMISSION", anyEmission);
            mat.SetFloat("_UseEmission", anyEmission ? 1f : 0f);

            // Orthogonal Multi-Mask Decomposition (Case B+)
            string maskMode = !string.IsNullOrEmpty(detail?.mask_mode) ? detail.mask_mode : (manifest?.mask_mode ?? "layered");
            if (string.Equals(maskMode, "orthogonal", StringComparison.OrdinalIgnoreCase))
            {
                var oc = detail?.orthogonal_channels ?? manifest?.orthogonal_channels ?? new OneClickOrthogonalChannels();
                if (mat.HasProperty("_MaskMode"))          mat.SetFloat("_MaskMode", 1f);
                if (mat.HasProperty("_ChannelMaskSelect")) mat.SetVector("_ChannelMaskSelect", new Vector4(oc.albedo, oc.normal, oc.smoothness, oc.metallic));
            }
            else if (mat.HasProperty("_MaskMode"))
            {
                mat.SetFloat("_MaskMode", 0f);
            }

            // Height-Modulated Mask Blending (HeightLerp)
            bool wantsHeightBlend = anyLayerHeight
                                 || (detail != null && detail.height_blend)
                                 || (detail == null && manifest != null && manifest.height_blend);
            OneClickUtils.SetKeyword(mat, "_HEIGHTBLEND", wantsHeightBlend);
            if (mat.HasProperty("_UseHeightBlend")) mat.SetFloat("_UseHeightBlend", wantsHeightBlend ? 1f : 0f);

            // Triplanar Projection / Slope Mask / Vertex Color Mask
            bool multiMatMesh = manifest?.materials != null && manifest.materials.Length > 1;
            bool wantsTriplanar = ((detail != null && detail.triplanar) || (detail == null && manifest != null && manifest.triplanar))
                               && !multiMatMesh;
            OneClickUtils.SetKeyword(mat, "_TRIPLANAR", wantsTriplanar);
            if (mat.HasProperty("_UseTriplanar")) mat.SetFloat("_UseTriplanar", wantsTriplanar ? 1f : 0f);
            float triBlend = detail != null && detail.triplanar_blend > 0f
                ? detail.triplanar_blend
                : (manifest != null && manifest.triplanar_blend > 0f ? manifest.triplanar_blend : 0.25f);
            if (mat.HasProperty("_TriplanarBlend")) mat.SetFloat("_TriplanarBlend", triBlend);

            bool wantsSlope = (detail != null && detail.slope_mask) || (detail == null && manifest != null && manifest.slope_mask);
            OneClickUtils.SetKeyword(mat, "_SLOPE_MASK", wantsSlope);
            if (mat.HasProperty("_UseSlopeMask")) mat.SetFloat("_UseSlopeMask", wantsSlope ? 1f : 0f);

            bool wantsVtxCol = (detail != null && detail.vertex_color_mask) || (detail == null && manifest != null && manifest.vertex_color_mask);
            OneClickUtils.SetKeyword(mat, "_VERTEX_COLOR_MASK", wantsVtxCol);
            if (mat.HasProperty("_UseVertexColorMask")) mat.SetFloat("_UseVertexColorMask", wantsVtxCol ? 1f : 0f);

            string alphaMode = detail?.alpha_mode ?? manifest?.alpha_mode ?? "opaque";
            ApplyAlphaMode(mat, alphaMode, isBuiltinStandard: false);

            EditorUtility.SetDirty(mat);
            if (saveAssets)
                AssetDatabase.SaveAssets();
            Debug.Log($"[1Click] Layered material '{mat.name}' ({layerCount} layers) saved → {matPath}");
            return mat;
        }

        static Material TryBuildShaderGraphMaterial(
            string matName, string assetFolderRel,
            OneClickManifest manifest, OneClickMaterialDetail detail,
            Material standardMat, Material layeredMat)
        {
            string safe = OneClickUtils.Sanitize(matName);
            if (string.IsNullOrEmpty(safe)) safe = "Material";

            Texture2D GetTex(Material m, string prop) => (m != null && m.HasProperty(prop)) ? m.GetTexture(prop) as Texture2D : null;
            Texture2D alb   = layeredMat != null ? GetTex(layeredMat, "_BaseMap")          : GetTex(standardMat, "_BaseMap");
            Texture2D nrm   = layeredMat != null ? GetTex(layeredMat, "_BumpMap")          : GetTex(standardMat, "_BumpMap");
            Texture2D ms    = layeredMat != null ? GetTex(layeredMat, "_MetallicGlossMap") : GetTex(standardMat, "_MetallicGlossMap");
            Texture2D occ   = layeredMat != null ? GetTex(layeredMat, "_OcclusionMap")     : GetTex(standardMat, "_OcclusionMap");
            Texture2D emi   = layeredMat != null ? GetTex(layeredMat, "_EmissionMap")      : GetTex(standardMat, "_EmissionMap");
            Texture2D msk   = GetTex(layeredMat, "_MaskMap");
            Texture2D l1    = GetTex(layeredMat, "_Layer1_BaseMap");
            Texture2D l1Nrm = GetTex(layeredMat, "_Layer1_BumpMap");
            Texture2D l1Ms  = GetTex(layeredMat, "_Layer1_MetallicGlossMap");

            Shader sgShader = OneClickShaderGraphBuilder.TryBuildShaderGraph(
                assetFolderRel, safe, detail, manifest, alb, nrm, ms, occ, emi, msk, l1, l1Nrm, l1Ms);
            if (sgShader == null) return null;

            string sgMatPath = $"{assetFolderRel}/{safe}_ShaderGraph.mat";
            Material sgMat = LoadOrCreateMaterial(sgMatPath, sgShader);
            void Bind(string prop, Texture2D tex)
            {
                if (tex != null && sgMat.HasProperty(prop)) sgMat.SetTexture(prop, tex);
            }
            Bind("_BaseMap", alb);
            Bind("_BumpMap", nrm);
            Bind("_MetallicGlossMap", ms);
            Bind("_OcclusionMap", occ);
            Bind("_EmissionMap", emi);
            Bind("_MaskMap", msk);
            Bind("_Layer1_BaseMap", l1);
            Bind("_Layer1_BumpMap", l1Nrm);
            Bind("_Layer1_MetallicGlossMap", l1Ms);

            float[] l0Pan = detail != null
                ? ((detail.layers != null && detail.layers.Length >= 1 && detail.layers[0]?.uv_pan_speed != null && detail.layers[0].uv_pan_speed.Length >= 2)
                    ? detail.layers[0].uv_pan_speed : detail.uv_pan_speed)
                : ((manifest?.layers != null && manifest.layers.Length >= 1 && manifest.layers[0]?.uv_pan_speed != null && manifest.layers[0].uv_pan_speed.Length >= 2)
                    ? manifest.layers[0].uv_pan_speed : manifest?.uv_pan_speed);
            if (l0Pan != null && l0Pan.Length >= 2 && sgMat.HasProperty("_UVPanSpeed"))
                sgMat.SetVector("_UVPanSpeed", new Vector4(l0Pan[0], l0Pan[1], 0f, 0f));

            var layersArr = detail != null ? detail.layers : manifest?.layers;
            float[] l0Scale = (layersArr != null && layersArr.Length >= 1) ? layersArr[0]?.uv_scale : null;
            if (l0Scale != null && l0Scale.Length >= 2 && sgMat.HasProperty("_UVTiling"))
                sgMat.SetVector("_UVTiling", new Vector4(l0Scale[0], l0Scale[1], 0f, 0f));

            float[] l1Pan = (layersArr != null && layersArr.Length >= 2) ? layersArr[1]?.uv_pan_speed : null;
            if (l1Pan != null && l1Pan.Length >= 2 && sgMat.HasProperty("_Layer1_UVPan"))
                sgMat.SetVector("_Layer1_UVPan", new Vector4(l1Pan[0], l1Pan[1], 0f, 0f));

            float[] l1Scale = (layersArr != null && layersArr.Length >= 2) ? layersArr[1]?.uv_scale : null;
            if (l1Scale != null && l1Scale.Length >= 2 && sgMat.HasProperty("_Layer1_UVTiling"))
                sgMat.SetVector("_Layer1_UVTiling", new Vector4(l1Scale[0], l1Scale[1], 0f, 0f));

            float[] n2Pan = detail != null ? detail.normal2_pan_speed : manifest?.normal2_pan_speed;
            if (n2Pan != null && n2Pan.Length >= 2 && sgMat.HasProperty("_Normal2_UVPan"))
                sgMat.SetVector("_Normal2_UVPan", new Vector4(n2Pan[0], n2Pan[1], 0f, 0f));

            float[] n2Scale = detail != null ? detail.normal2_uv_scale : manifest?.normal2_uv_scale;
            if (n2Scale != null && n2Scale.Length >= 2 && sgMat.HasProperty("_Normal2_UVTiling"))
                sgMat.SetVector("_Normal2_UVTiling", new Vector4(n2Scale[0], n2Scale[1], 0f, 0f));

            float fbFps = detail != null ? detail.flipbook_fps : (manifest != null ? manifest.flipbook_fps : 0f);
            if (sgMat.HasProperty("_FlipbookFPS"))
                sgMat.SetFloat("_FlipbookFPS", fbFps > 0f ? fbFps : 12f);

            bool hasDepth = detail != null ? detail.has_depth_intersection : (manifest != null && manifest.has_depth_intersection);
            float depthDist = detail != null ? detail.intersection_distance : (manifest != null ? manifest.intersection_distance : 0f);
            if (hasDepth && sgMat.HasProperty("_IntersectionDepth"))
                sgMat.SetFloat("_IntersectionDepth", Mathf.Max(0.05f, depthDist > 0f ? depthDist : 0.5f));

            EditorUtility.SetDirty(sgMat);
            Debug.Log($"[1Click] ShaderGraph material '{sgMat.name}' saved → {sgMatPath}");
            return sgMat;
        }

        static Texture2D FindLayerTex(
            OneClickLayerInfo layer,
            Dictionary<string, Texture2D> byFilename,
            Dictionary<string, Texture2D> folderTex,
            string layerPrefix,
            string[] tokens)
        {
            if (layer?.textures != null)
            {
                foreach (string fn in layer.textures)
                {
                    if (string.IsNullOrEmpty(fn)) continue;
                    string stem = OneClickUtils.NormalizeFileStem(fn, out string trimmed);
                    if (OneClickUtils.MatchesTokens(stem, trimmed, tokens) &&
                        byFilename.TryGetValue(fn.ToLowerInvariant(), out var found))
                        return found;
                }
            }
            return FindTextureForPrefix(folderTex, tokens, layerPrefix, allowUnprefixed: false, excludeLayers: false);
        }

        static void ApplyAlphaMode(Material mat, string alphaMode, bool isBuiltinStandard)
        {
            string mode = (alphaMode ?? "opaque").ToLowerInvariant();
            if (isBuiltinStandard)
            {
                if (mode == "cutout")
                {
                    mat.SetFloat("_Mode", 1f);
                    mat.EnableKeyword("_ALPHATEST_ON");
                    mat.SetOverrideTag("RenderType", "TransparentCutout");
                    mat.renderQueue = (int)RenderQueue.AlphaTest;
                }
                else if (mode == "transparent")
                {
                    mat.SetFloat("_Mode", 3f);
                    mat.EnableKeyword("_ALPHABLEND_ON");
                    mat.SetOverrideTag("RenderType", "Transparent");
                    mat.renderQueue = (int)RenderQueue.Transparent;
                }
                else
                {
                    mat.SetFloat("_Mode", 0f);
                    mat.SetOverrideTag("RenderType", "Opaque");
                    mat.renderQueue = -1;
                }
                return;
            }

            if (mode == "cutout")
            {
                if (mat.HasProperty("_Surface"))   mat.SetFloat("_Surface", 0f);
                if (mat.HasProperty("_AlphaClip")) mat.SetFloat("_AlphaClip", 1f);
                if (mat.HasProperty("_Cutoff"))    mat.SetFloat("_Cutoff", 0.5f);
                if (mat.HasProperty("_ZWrite"))    mat.SetFloat("_ZWrite", 1f);
                mat.EnableKeyword("_ALPHATEST_ON");
                mat.DisableKeyword("_SURFACE_TYPE_TRANSPARENT");
                mat.SetOverrideTag("RenderType", "TransparentCutout");
                mat.renderQueue = (int)RenderQueue.AlphaTest;
                mat.SetShaderPassEnabled("ShadowCaster", true);
            }
            else if (mode == "transparent")
            {
                if (mat.HasProperty("_Surface"))   mat.SetFloat("_Surface", 1f);
                if (mat.HasProperty("_AlphaClip")) mat.SetFloat("_AlphaClip", 0f);
                if (mat.HasProperty("_SrcBlend"))  mat.SetFloat("_SrcBlend", (float)BlendMode.SrcAlpha);
                if (mat.HasProperty("_DstBlend"))  mat.SetFloat("_DstBlend", (float)BlendMode.OneMinusSrcAlpha);
                if (mat.HasProperty("_ZWrite"))    mat.SetFloat("_ZWrite", 0f);
                mat.EnableKeyword("_SURFACE_TYPE_TRANSPARENT");
                mat.DisableKeyword("_ALPHATEST_ON");
                mat.SetOverrideTag("RenderType", "Transparent");
                mat.renderQueue = (int)RenderQueue.Transparent;
                mat.SetShaderPassEnabled("ShadowCaster", false);
            }
            else
            {
                if (mat.HasProperty("_Surface"))   mat.SetFloat("_Surface", 0f);
                if (mat.HasProperty("_AlphaClip")) mat.SetFloat("_AlphaClip", 0f);
                if (mat.HasProperty("_SrcBlend"))  mat.SetFloat("_SrcBlend", (float)BlendMode.One);
                if (mat.HasProperty("_DstBlend"))  mat.SetFloat("_DstBlend", (float)BlendMode.Zero);
                if (mat.HasProperty("_ZWrite"))    mat.SetFloat("_ZWrite", 1f);
                mat.DisableKeyword("_ALPHATEST_ON");
                mat.DisableKeyword("_SURFACE_TYPE_TRANSPARENT");
                mat.SetOverrideTag("RenderType", "Opaque");
                mat.renderQueue = -1;
                mat.SetShaderPassEnabled("ShadowCaster", true);
            }
        }

        static Material LoadOrCreateMaterial(string matPath, Shader shader)
        {
            Material mat = AssetDatabase.LoadAssetAtPath<Material>(matPath);
            if (mat == null)
            {
                mat = new Material(shader);
                AssetDatabase.CreateAsset(mat, matPath);
            }
            else
            {
                mat.shader = shader;
            }
            return mat;
        }

        static void ResetMaterialState(Material mat)
        {
            foreach (string kw in _allManageableKeywords)
                mat.DisableKeyword(kw);
            foreach (string tp in _allManageableTexProps)
                if (mat.HasProperty(tp)) mat.SetTexture(tp, null);
            mat.globalIlluminationFlags = MaterialGlobalIlluminationFlags.EmissiveIsBlack;
        }

        internal static OneClickMaterialDetail FindMaterialDetail(OneClickManifest manifest, string matName)
        {
            if (manifest?.material_details == null) return null;
            string safe = OneClickUtils.Sanitize(matName);
            foreach (var d in manifest.material_details)
            {
                if (d == null) continue;
                if (string.Equals(d.name, matName, StringComparison.OrdinalIgnoreCase) ||
                    string.Equals(d.safe_name, safe, StringComparison.OrdinalIgnoreCase))
                    return d;
            }
            return null;
        }

        internal static bool HasLayeredData(OneClickManifest manifest, OneClickMaterialDetail detail)
        {
            return detail != null
                ? ((detail.layers != null && detail.layers.Length >= 2) || !string.IsNullOrEmpty(detail.mask_map))
                : (manifest != null && ((manifest.layers != null && manifest.layers.Length >= 2) || !string.IsNullOrEmpty(manifest.mask_map)));
        }

        internal static bool WantsShaderGraph(OneClickManifest manifest, OneClickMaterialDetail detail)
        {
            return detail != null ? detail.needs_shader_graph : (manifest != null && manifest.needs_shader_graph);
        }

        internal static bool ShouldPreferShaderGraph(OneClickManifest manifest, OneClickMaterialDetail detail, bool hasLayeredData)
        {
            if (!WantsShaderGraph(manifest, detail)) return false;
            bool hasUvAnim = detail != null ? detail.has_uv_animation : (manifest != null && manifest.has_uv_animation);
            bool hasDepth  = detail != null ? detail.has_depth_intersection : (manifest != null && manifest.has_depth_intersection);
            int[] fbGrid   = detail != null ? detail.flipbook_grid : manifest?.flipbook_grid;
            bool hasFlip   = fbGrid != null && fbGrid.Length >= 2 && (fbGrid[0] > 1 || fbGrid[1] > 1);
            return hasUvAnim || hasDepth || hasFlip || !hasLayeredData;
        }

        internal static bool ShouldPreferLayered(OneClickManifest manifest, bool preferLayeredFlag, bool hasLayeredData)
        {
            if (!hasLayeredData) return false;
            return preferLayeredFlag
                || string.Equals(manifest?.export_mode, "mask_preserving", StringComparison.OrdinalIgnoreCase)
                || string.Equals(manifest?.export_mode, "both", StringComparison.OrdinalIgnoreCase);
        }

        static Dictionary<string, Texture2D> GatherTextures(string assetFolderRel)
        {
            string[] guids = AssetDatabase.FindAssets("t:Texture2D", new[] { assetFolderRel });
            var map = new Dictionary<string, Texture2D>(StringComparer.OrdinalIgnoreCase);
            foreach (string guid in guids)
            {
                string p  = AssetDatabase.GUIDToAssetPath(guid);
                string ln = "_" + Path.GetFileNameWithoutExtension(p).ToLowerInvariant() + "_";
                var tex   = AssetDatabase.LoadAssetAtPath<Texture2D>(p);
                if (tex != null) map[ln] = tex;
            }
            return map;
        }

        static Dictionary<string, Texture2D> GatherTexturesByFilename(string assetFolderRel)
        {
            string[] guids = AssetDatabase.FindAssets("t:Texture2D", new[] { assetFolderRel });
            var map = new Dictionary<string, Texture2D>(StringComparer.OrdinalIgnoreCase);
            foreach (string guid in guids)
            {
                string p   = AssetDatabase.GUIDToAssetPath(guid);
                string fn  = Path.GetFileName(p).ToLowerInvariant();
                var tex    = AssetDatabase.LoadAssetAtPath<Texture2D>(p);
                if (tex != null) map[fn] = tex;
            }
            return map;
        }

        static bool IsDetailKey(string key) =>
            key.Contains("_detailnormal") || key.Contains("_detail_normal") || key.Contains("_detailnrm") ||
            key.Contains("_detailalbedo") || key.Contains("_detail_albedo") ||
            key.Contains("_detailmask")   || key.Contains("_detail_mask");

        static Texture2D FindTextureForPrefix(
            Dictionary<string, Texture2D> map,
            string[] tokens,
            string matPrefix,
            bool allowUnprefixed,
            bool excludeLayers,
            bool excludeDetail = true)
        {
            // 1) Exact material prefix + trailing channel suffix match
            foreach (var kv in map)
            {
                if (!kv.Key.StartsWith(matPrefix, StringComparison.Ordinal)) continue;
                if (excludeLayers && kv.Key.Contains("_layer")) continue;
                if (excludeDetail && IsDetailKey(kv.Key)) continue;
                string stem = kv.Key.TrimEnd('_');
                if (OneClickUtils.MatchesTokens(stem, stem, tokens))
                    return kv.Value;
            }

            // 2) Exact material prefix + substring match
            foreach (string token in tokens)
            {
                foreach (var kv in map)
                {
                    if (!kv.Key.StartsWith(matPrefix, StringComparison.Ordinal)) continue;
                    if (excludeLayers && kv.Key.Contains("_layer")) continue;
                    if (excludeDetail && IsDetailKey(kv.Key)) continue;
                    if (kv.Key.Contains(token))
                        return kv.Value;
                }
            }

            if (!allowUnprefixed) return null;

            // 3) Single-material fallback: suffix match across folder
            foreach (var kv in map)
            {
                if (excludeLayers && kv.Key.Contains("_layer")) continue;
                if (excludeDetail && IsDetailKey(kv.Key)) continue;
                string stem = kv.Key.TrimEnd('_');
                if (OneClickUtils.MatchesTokens(stem, stem, tokens))
                    return kv.Value;
            }
            foreach (string token in tokens)
            {
                foreach (var kv in map)
                {
                    if (excludeLayers && kv.Key.Contains("_layer")) continue;
                    if (excludeDetail && IsDetailKey(kv.Key)) continue;
                    if (kv.Key.Contains(token))
                        return kv.Value;
                }
            }
            return null;
        }
    }
}
#endif
