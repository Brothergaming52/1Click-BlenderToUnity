Shader "1Click/URP Layered Lit"
{
    Properties
    {
        // ── Mask & Layer Control ──
        _LayerCount("Active Layers (1-4)", Range(1, 4)) = 2
        _MaskMap("Mask Map (R=L1/Alb, G=L2/Nrm, B=L3/Sm, A=Opacity)", 2D) = "black" {}
        _Mask1("Mask 1 Override (Gray)", 2D) = "black" {}
        _Mask2("Mask 2 Override (Gray)", 2D) = "black" {}
        _Mask3("Mask 3 Override (Gray)", 2D) = "black" {}
        _MaskSharpness("Mask Contrast", Range(0.1, 8.0)) = 1.0
        _MaskMode("Mask Mode (0=Layered, 1=Orthogonal)", Float) = 0.0
        _ChannelMaskSelect("Orthogonal Mask Indices (Alb,Nrm,Sm,Met)", Vector) = (1, 1, 1, 1)
        _HeightBlend("Height Blend Transition Softness", Range(0.01, 1.0)) = 0.15
        [Toggle(_SEPARATE_MASKS)] _UseSeparateMasks("Use Separate Mask Textures", Float) = 0.0
        [Toggle(_HEIGHTBLEND)] _UseHeightBlend("Enable Height-Modulated Mask Blending", Float) = 0.0

        // ── World-Space Slope / Triplanar / Vertex Color Masks ──
        [Toggle(_TRIPLANAR)] _UseTriplanar("Enable Triplanar Projection", Float) = 0.0
        _TriplanarScale("Triplanar World Scale", Float) = 1.0
        _TriplanarBlend("Triplanar Blend Softness", Range(0.01, 1.0)) = 0.25
        [Toggle(_SLOPE_MASK)] _UseSlopeMask("Enable World-Space Slope Mask", Float) = 0.0
        _SlopeThreshold("Slope Up Threshold", Range(-1.0, 1.0)) = 0.5
        _SlopeSmoothness("Slope Blend Range", Range(0.01, 1.0)) = 0.15
        [Toggle(_VERTEX_COLOR_MASK)] _UseVertexColorMask("Enable Vertex Color Mask", Float) = 0.0
        _VertexColorChannel("Vertex Color Channel (0=R,1=G,2=B,3=A,4=RGB)", Range(0, 4)) = 0.0

        // ── Layer 0 (Base — matches URP Lit standard property names) ──
        [MainTexture] _BaseMap("Layer 0 Albedo", 2D) = "white" {}
        [MainColor] _BaseColor("Layer 0 Color", Color) = (1,1,1,1)
        _Cutoff("Alpha Cutoff", Range(0.0, 1.0)) = 0.5
        _Smoothness("Layer 0 Smoothness", Range(0.0, 1.0)) = 0.5
        _Metallic("Layer 0 Metallic", Range(0.0, 1.0)) = 0.0
        _MetallicGlossMap("Layer 0 MetallicSmoothness", 2D) = "white" {}
        _BumpScale("Layer 0 Normal Scale", Float) = 1.0
        [Normal] _BumpMap("Layer 0 Normal Map", 2D) = "bump" {}
        _Parallax("Layer 0 Height Scale", Range(0.005, 0.08)) = 0.02
        _ParallaxMap("Layer 0 Height Map", 2D) = "gray" {}
        _OcclusionStrength("Layer 0 Occlusion Strength", Range(0.0, 1.0)) = 1.0
        _OcclusionMap("Layer 0 Occlusion", 2D) = "white" {}
        [HDR] _EmissionColor("Emission Color", Color) = (0,0,0)
        _EmissionMap("Emission", 2D) = "white" {}

        // ── Layer 1 ──
        _Layer1_BaseMap("Layer 1 Albedo", 2D) = "white" {}
        _Layer1_BaseColor("Layer 1 Color", Color) = (1,1,1,1)
        _Layer1_Smoothness("Layer 1 Smoothness", Range(0.0, 1.0)) = 0.5
        _Layer1_Metallic("Layer 1 Metallic", Range(0.0, 1.0)) = 0.0
        _Layer1_MetallicGlossMap("Layer 1 MetallicSmoothness", 2D) = "white" {}
        _Layer1_BumpScale("Layer 1 Normal Scale", Float) = 1.0
        [Normal] _Layer1_BumpMap("Layer 1 Normal Map", 2D) = "bump" {}
        _Layer1_ParallaxMap("Layer 1 Height Map", 2D) = "gray" {}
        _Layer1_OcclusionStrength("Layer 1 Occlusion Strength", Range(0.0, 1.0)) = 1.0
        _Layer1_OcclusionMap("Layer 1 Occlusion", 2D) = "white" {}

        // ── Layer 2 ──
        _Layer2_BaseMap("Layer 2 Albedo", 2D) = "white" {}
        _Layer2_BaseColor("Layer 2 Color", Color) = (1,1,1,1)
        _Layer2_Smoothness("Layer 2 Smoothness", Range(0.0, 1.0)) = 0.5
        _Layer2_Metallic("Layer 2 Metallic", Range(0.0, 1.0)) = 0.0
        _Layer2_MetallicGlossMap("Layer 2 MetallicSmoothness", 2D) = "white" {}
        _Layer2_BumpScale("Layer 2 Normal Scale", Float) = 1.0
        [Normal] _Layer2_BumpMap("Layer 2 Normal Map", 2D) = "bump" {}
        _Layer2_ParallaxMap("Layer 2 Height Map", 2D) = "gray" {}
        _Layer2_OcclusionStrength("Layer 2 Occlusion Strength", Range(0.0, 1.0)) = 1.0
        _Layer2_OcclusionMap("Layer 2 Occlusion", 2D) = "white" {}

        // ── Layer 3 ──
        _Layer3_BaseMap("Layer 3 Albedo", 2D) = "white" {}
        _Layer3_BaseColor("Layer 3 Color", Color) = (1,1,1,1)
        _Layer3_Smoothness("Layer 3 Smoothness", Range(0.0, 1.0)) = 0.5
        _Layer3_Metallic("Layer 3 Metallic", Range(0.0, 1.0)) = 0.0
        _Layer3_MetallicGlossMap("Layer 3 MetallicSmoothness", 2D) = "white" {}
        _Layer3_BumpScale("Layer 3 Normal Scale", Float) = 1.0
        [Normal] _Layer3_BumpMap("Layer 3 Normal Map", 2D) = "bump" {}
        _Layer3_ParallaxMap("Layer 3 Height Map", 2D) = "gray" {}
        _Layer3_OcclusionStrength("Layer 3 Occlusion Strength", Range(0.0, 1.0)) = 1.0
        _Layer3_OcclusionMap("Layer 3 Occlusion", 2D) = "white" {}

        // ── Blending & Surface state ──
        _Surface("__surface", Float) = 0.0
        _Blend("__blend", Float) = 0.0
        _Cull("__cull", Float) = 2.0
        [ToggleUI] _AlphaClip("__clip", Float) = 0.0
        [HideInInspector] _SrcBlend("__src", Float) = 1.0
        [HideInInspector] _DstBlend("__dst", Float) = 0.0
        [HideInInspector] _SrcBlendAlpha("__srcA", Float) = 1.0
        [HideInInspector] _DstBlendAlpha("__dstA", Float) = 0.0
        [HideInInspector] _ZWrite("__zw", Float) = 1.0
        [HideInInspector] _AlphaToMask("__alphaToMask", Float) = 0.0
        [ToggleUI] _ReceiveShadows("Receive Shadows", Float) = 1.0

        // ── Material Feature Toggles ──
        [Toggle(_NORMALMAP)] _UseNormalMap("Enable Normal Maps", Float) = 1.0
        [Toggle(_METALLICSPECGLOSSMAP)] _UseMetallicMap("Enable MetallicSmoothness Maps", Float) = 1.0
        [Toggle(_OCCLUSIONMAP)] _UseOcclusionMap("Enable Occlusion Maps", Float) = 1.0
        [Toggle(_EMISSION)] _UseEmission("Enable Emission", Float) = 0.0
        [Toggle(_MASKMAP)] _UseMaskMap("Enable Mask Map", Float) = 1.0
    }

    SubShader
    {
        Tags
        {
            "RenderType" = "Opaque"
            "RenderPipeline" = "UniversalPipeline"
            "UniversalMaterialType" = "Lit"
            "IgnoreProjector" = "True"
        }
        LOD 300

        HLSLINCLUDE
        #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Core.hlsl"
        #include "Packages/com.unity.render-pipelines.core/ShaderLibrary/CommonMaterial.hlsl"
        #include "Packages/com.unity.render-pipelines.core/ShaderLibrary/GlobalSamplers.hlsl"
        #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/SurfaceInput.hlsl"
        #include "Packages/com.unity.render-pipelines.core/ShaderLibrary/ParallaxMapping.hlsl"
        #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/DBuffer.hlsl"
        #include "Packages/com.unity.render-pipelines.core/ShaderLibrary/DebugMipmapStreamingMacros.hlsl"

        CBUFFER_START(UnityPerMaterial)
            float4 _BaseMap_ST;
            float4 _BaseMap_TexelSize;
            float4 _MaskMap_ST;
            float4 _Layer1_BaseMap_ST;
            float4 _Layer2_BaseMap_ST;
            float4 _Layer3_BaseMap_ST;
            float4 _DetailAlbedoMap_ST;

            half4 _BaseColor;
            half4 _Layer1_BaseColor;
            half4 _Layer2_BaseColor;
            half4 _Layer3_BaseColor;
            half4 _EmissionColor;
            half4 _ChannelMaskSelect;

            half _LayerCount;
            half _MaskSharpness;
            half _MaskMode;
            half _HeightBlend;
            half _TriplanarScale;
            half _TriplanarBlend;
            half _SlopeThreshold;
            half _SlopeSmoothness;
            half _VertexColorChannel;

            half _Cutoff;
            half _Smoothness;
            half _Metallic;
            half _BumpScale;
            half _Parallax;
            half _OcclusionStrength;

            half _Layer1_Smoothness;
            half _Layer1_Metallic;
            half _Layer1_BumpScale;
            half _Layer1_OcclusionStrength;

            half _Layer2_Smoothness;
            half _Layer2_Metallic;
            half _Layer2_BumpScale;
            half _Layer2_OcclusionStrength;

            half _Layer3_Smoothness;
            half _Layer3_Metallic;
            half _Layer3_BumpScale;
            half _Layer3_OcclusionStrength;

            half _Surface;
            UNITY_TEXTURE_STREAMING_DEBUG_VARS;
        CBUFFER_END

        // Reuse SurfaceInput samplers (sampler_BaseMap / sampler_BumpMap) + 1 mask sampler
        // so all 4 PBR layers stay well within D3D11/SM5's 16-sampler limit.
        TEXTURE2D(_MaskMap);                 SAMPLER(sampler_MaskMap);
        TEXTURE2D(_Mask1);
        TEXTURE2D(_Mask2);
        TEXTURE2D(_Mask3);

        TEXTURE2D(_MetallicGlossMap);
        TEXTURE2D(_OcclusionMap);
        TEXTURE2D(_ParallaxMap);

        TEXTURE2D(_Layer1_BaseMap);
        TEXTURE2D(_Layer1_BumpMap);
        TEXTURE2D(_Layer1_MetallicGlossMap);
        TEXTURE2D(_Layer1_ParallaxMap);
        TEXTURE2D(_Layer1_OcclusionMap);

        TEXTURE2D(_Layer2_BaseMap);
        TEXTURE2D(_Layer2_BumpMap);
        TEXTURE2D(_Layer2_MetallicGlossMap);
        TEXTURE2D(_Layer2_ParallaxMap);
        TEXTURE2D(_Layer2_OcclusionMap);

        TEXTURE2D(_Layer3_BaseMap);
        TEXTURE2D(_Layer3_BumpMap);
        TEXTURE2D(_Layer3_MetallicGlossMap);
        TEXTURE2D(_Layer3_ParallaxMap);
        TEXTURE2D(_Layer3_OcclusionMap);

        // Per-invocation shader state populated by Forward/GBuffer fragments before StandardLit evaluation
        static float3 g_OneClickPosWS = float3(0, 0, 0);
        static half3  g_OneClickNrmWS = half3(0, 1, 0);
        static half4  g_OneClickVtxCol = half4(1, 1, 1, 1);

        void ApplyPerPixelDisplacement(half3 viewDirTS, inout float2 uv)
        {
        #if defined(_PARALLAXMAP)
            uv += ParallaxMapping(TEXTURE2D_ARGS(_ParallaxMap, sampler_LinearRepeat), viewDirTS, _Parallax, uv);
        #endif
        }

        half ShapeMask(half m)
        {
            return saturate((m - half(0.5)) * _MaskSharpness + half(0.5));
        }

        half ComputeHeightMask(half hBase, half hTop, half mask, half sharpness)
        {
            half m = saturate((mask - half(0.5)) * sharpness + half(0.5));
        #if defined(_HEIGHTBLEND)
            half contrast = max(half(0.01), _HeightBlend);
            half bias = lerp(half(-1.0) - contrast, half(1.0) + contrast, m);
            return saturate(((hTop - hBase) + bias) / (half(2.0) * contrast) + half(0.5));
        #else
            return m;
        #endif
        }

        half PickChannelMask(half4 masks, half idx1Based)
        {
            if (idx1Based < half(0.5)) return half(0.0);
            if (idx1Based < half(1.5)) return masks.r;
            if (idx1Based < half(2.5)) return masks.g;
            return masks.b;
        }

        half3 ComputeTriplanarWeights(half3 normalWS)
        {
            half sharp = max(half(1.0), (half(1.0) - _TriplanarBlend) * half(16.0));
            half3 w = pow(abs(normalize(normalWS)) + half3(1e-4, 1e-4, 1e-4), sharp);
            return w / max(w.x + w.y + w.z, half(1e-4));
        }

        half4 SampleTextureLayerAware(TEXTURE2D_PARAM(tex, smp), float2 uv, float3 posWS, half3 normalWS)
        {
        #if defined(_TRIPLANAR)
            half3 w = ComputeTriplanarWeights(normalWS);
            float3 p = posWS * _TriplanarScale;
            half4 cx = SAMPLE_TEXTURE2D(tex, smp, p.zy);
            half4 cy = SAMPLE_TEXTURE2D(tex, smp, p.xz);
            half4 cz = SAMPLE_TEXTURE2D(tex, smp, p.xy);
            return cx * w.x + cy * w.y + cz * w.z;
        #else
            return SAMPLE_TEXTURE2D(tex, smp, uv);
        #endif
        }

        half3 SampleNormalLayerAware(TEXTURE2D_PARAM(bumpTex, smp), float2 uv, half bumpScale, float3 posWS, half3 normalWS)
        {
        #if defined(_NORMALMAP)
            #if defined(_TRIPLANAR)
                half3 w = ComputeTriplanarWeights(normalWS);
                float3 p = posWS * _TriplanarScale;
                half3 nx = UnpackNormalScale(SAMPLE_TEXTURE2D(bumpTex, smp, p.zy), bumpScale);
                half3 ny = UnpackNormalScale(SAMPLE_TEXTURE2D(bumpTex, smp, p.xz), bumpScale);
                half3 nz = UnpackNormalScale(SAMPLE_TEXTURE2D(bumpTex, smp, p.xy), bumpScale);
                return normalize(nx * w.x + ny * w.y + nz * w.z);
            #else
                return SampleNormal(uv, TEXTURE2D_ARGS(bumpTex, smp), bumpScale);
            #endif
        #else
            return half3(0.0h, 0.0h, 1.0h);
        #endif
        }

        void SampleLayerPBR(
            float2 uv,
            float3 posWS,
            half3 worldNrm,
            TEXTURE2D_PARAM(albedoMap, sampler_albedoMap),
            TEXTURE2D_PARAM(bumpMap, sampler_bumpMap),
            TEXTURE2D_PARAM(msMap, sampler_msMap),
            TEXTURE2D_PARAM(heightMap, sampler_heightMap),
            TEXTURE2D_PARAM(occMap, sampler_occMap),
            half4 baseColor, half metallicScalar, half smoothnessScalar, half bumpScale, half occStrength,
            out half3 albedo, out half alpha, out half metallic, out half smoothness, out half3 normalTS, out half occlusion, out half heightVal)
        {
            half4 col = SampleTextureLayerAware(TEXTURE2D_ARGS(albedoMap, sampler_albedoMap), uv, posWS, worldNrm) * baseColor;
            albedo = col.rgb;
            alpha = col.a;

        #ifdef _METALLICSPECGLOSSMAP
            half4 mg = SampleTextureLayerAware(TEXTURE2D_ARGS(msMap, sampler_msMap), uv, posWS, worldNrm);
            metallic = mg.r;
            smoothness = mg.a * smoothnessScalar;
        #else
            metallic = metallicScalar;
            smoothness = smoothnessScalar;
        #endif

            normalTS = SampleNormalLayerAware(TEXTURE2D_ARGS(bumpMap, sampler_bumpMap), uv, bumpScale, posWS, worldNrm);

        #ifdef _HEIGHTBLEND
            heightVal = SampleTextureLayerAware(TEXTURE2D_ARGS(heightMap, sampler_heightMap), uv, posWS, worldNrm).r;
        #else
            heightVal = half(0.5);
        #endif

        #ifdef _OCCLUSIONMAP
            half occ = SampleTextureLayerAware(TEXTURE2D_ARGS(occMap, sampler_occMap), uv, posWS, worldNrm).g;
            occlusion = LerpWhiteTo(occ, occStrength);
        #else
            occlusion = half(1.0);
        #endif
        }

        inline void InitializeLayeredLitSurfaceData(
            float2 uv, float3 posWS, half3 normalWS, half4 vertexColor, out SurfaceData outSurfaceData)
        {
            outSurfaceData = (SurfaceData)0;

            half3 alb0, nrm0;
            half a0, met0, sm0, occ0, h0;
            SampleLayerPBR(
                uv, posWS, normalWS,
                TEXTURE2D_ARGS(_BaseMap, sampler_BaseMap),
                TEXTURE2D_ARGS(_BumpMap, sampler_BumpMap),
                TEXTURE2D_ARGS(_MetallicGlossMap, sampler_LinearRepeat),
                TEXTURE2D_ARGS(_ParallaxMap, sampler_LinearRepeat),
                TEXTURE2D_ARGS(_OcclusionMap, sampler_LinearRepeat),
                _BaseColor, _Metallic, _Smoothness, _BumpScale, _OcclusionStrength,
                alb0, a0, met0, sm0, nrm0, occ0, h0
            );

            half3 alb = alb0;
            half alpha = a0;
            half met = met0;
            half sm = sm0;
            half3 nrm = nrm0;
            half occ = occ0;
            half activeHeight = h0;

            float2 maskUv = uv * _MaskMap_ST.xy + _MaskMap_ST.zw;
            half4 masks = half4(0, 0, 0, 1);
        #if defined(_MASKMAP)
            masks = SAMPLE_TEXTURE2D(_MaskMap, sampler_MaskMap, maskUv);
        #endif
        #if defined(_SEPARATE_MASKS)
            masks.r = SAMPLE_TEXTURE2D(_Mask1, sampler_LinearRepeat, maskUv).r;
            masks.g = SAMPLE_TEXTURE2D(_Mask2, sampler_LinearRepeat, maskUv).r;
            masks.b = SAMPLE_TEXTURE2D(_Mask3, sampler_LinearRepeat, maskUv).r;
        #endif

        #if defined(_SLOPE_MASK)
            half slopeDot = normalize(normalWS).y;
            half slopeM = smoothstep(_SlopeThreshold - _SlopeSmoothness, _SlopeThreshold + _SlopeSmoothness, slopeDot);
            masks.r = max(masks.r, slopeM);
        #endif

        #if defined(_VERTEX_COLOR_MASK)
            if (_VertexColorChannel < half(0.5))
                masks.r = max(masks.r, vertexColor.r);
            else if (_VertexColorChannel < half(1.5))
                masks.r = max(masks.r, vertexColor.g);
            else if (_VertexColorChannel < half(2.5))
                masks.r = max(masks.r, vertexColor.b);
            else if (_VertexColorChannel < half(3.5))
                masks.r = max(masks.r, vertexColor.a);
            else
                masks.rgb = max(masks.rgb, vertexColor.rgb);
        #endif

            if (_MaskMode > half(0.5))
            {
                // Orthogonal Multi-Mask Decomposition: Layer0 vs Layer1 with independent per-channel masks
                float2 uv1 = uv * _Layer1_BaseMap_ST.xy + _Layer1_BaseMap_ST.zw;
                half3 alb1, nrm1; half a1, met1, sm1, occ1, h1;
                SampleLayerPBR(
                    uv1, posWS, normalWS,
                    TEXTURE2D_ARGS(_Layer1_BaseMap, sampler_LinearRepeat),
                    TEXTURE2D_ARGS(_Layer1_BumpMap, sampler_LinearRepeat),
                    TEXTURE2D_ARGS(_Layer1_MetallicGlossMap, sampler_LinearRepeat),
                    TEXTURE2D_ARGS(_Layer1_ParallaxMap, sampler_LinearRepeat),
                    TEXTURE2D_ARGS(_Layer1_OcclusionMap, sampler_LinearRepeat),
                    _Layer1_BaseColor, _Layer1_Metallic, _Layer1_Smoothness, _Layer1_BumpScale, _Layer1_OcclusionStrength,
                    alb1, a1, met1, sm1, nrm1, occ1, h1
                );

                half mAlb = ComputeHeightMask(h0, h1, PickChannelMask(masks, _ChannelMaskSelect.x), _MaskSharpness);
                half mNrm = ComputeHeightMask(h0, h1, PickChannelMask(masks, _ChannelMaskSelect.y), _MaskSharpness);
                half mSm  = ComputeHeightMask(h0, h1, PickChannelMask(masks, _ChannelMaskSelect.z), _MaskSharpness);
                half mMet = ComputeHeightMask(h0, h1, PickChannelMask(masks, _ChannelMaskSelect.w), _MaskSharpness);

                alb = lerp(alb0, alb1, mAlb);
                alpha = lerp(a0, a1, mAlb);
                nrm = normalize(lerp(nrm0, nrm1, mNrm));
                sm  = lerp(sm0, sm1, mSm);
                met = lerp(met0, met1, mMet);
                occ = lerp(occ0, occ1, max(mAlb, mSm));
            }
            else
            {
                if (_LayerCount > 1.5h)
                {
                    float2 uv1 = uv * _Layer1_BaseMap_ST.xy + _Layer1_BaseMap_ST.zw;
                    half3 alb1, nrm1; half a1, met1, sm1, occ1, h1;
                    SampleLayerPBR(
                        uv1, posWS, normalWS,
                        TEXTURE2D_ARGS(_Layer1_BaseMap, sampler_LinearRepeat),
                        TEXTURE2D_ARGS(_Layer1_BumpMap, sampler_LinearRepeat),
                        TEXTURE2D_ARGS(_Layer1_MetallicGlossMap, sampler_LinearRepeat),
                        TEXTURE2D_ARGS(_Layer1_ParallaxMap, sampler_LinearRepeat),
                        TEXTURE2D_ARGS(_Layer1_OcclusionMap, sampler_LinearRepeat),
                        _Layer1_BaseColor, _Layer1_Metallic, _Layer1_Smoothness, _Layer1_BumpScale, _Layer1_OcclusionStrength,
                        alb1, a1, met1, sm1, nrm1, occ1, h1
                    );
                    half m1 = ComputeHeightMask(activeHeight, h1, masks.r, _MaskSharpness);
                    alb = lerp(alb, alb1, m1);
                    alpha = lerp(alpha, a1, m1);
                    met = lerp(met, met1, m1);
                    sm = lerp(sm, sm1, m1);
                    nrm = normalize(lerp(nrm, nrm1, m1));
                    occ = lerp(occ, occ1, m1);
                    activeHeight = lerp(activeHeight, h1, m1);
                }

                if (_LayerCount > 2.5h)
                {
                    float2 uv2 = uv * _Layer2_BaseMap_ST.xy + _Layer2_BaseMap_ST.zw;
                    half3 alb2, nrm2; half a2, met2, sm2, occ2, h2;
                    SampleLayerPBR(
                        uv2, posWS, normalWS,
                        TEXTURE2D_ARGS(_Layer2_BaseMap, sampler_LinearRepeat),
                        TEXTURE2D_ARGS(_Layer2_BumpMap, sampler_LinearRepeat),
                        TEXTURE2D_ARGS(_Layer2_MetallicGlossMap, sampler_LinearRepeat),
                        TEXTURE2D_ARGS(_Layer2_ParallaxMap, sampler_LinearRepeat),
                        TEXTURE2D_ARGS(_Layer2_OcclusionMap, sampler_LinearRepeat),
                        _Layer2_BaseColor, _Layer2_Metallic, _Layer2_Smoothness, _Layer2_BumpScale, _Layer2_OcclusionStrength,
                        alb2, a2, met2, sm2, nrm2, occ2, h2
                    );
                    half m2 = ComputeHeightMask(activeHeight, h2, masks.g, _MaskSharpness);
                    alb = lerp(alb, alb2, m2);
                    alpha = lerp(alpha, a2, m2);
                    met = lerp(met, met2, m2);
                    sm = lerp(sm, sm2, m2);
                    nrm = normalize(lerp(nrm, nrm2, m2));
                    occ = lerp(occ, occ2, m2);
                    activeHeight = lerp(activeHeight, h2, m2);
                }

                if (_LayerCount > 3.5h)
                {
                    float2 uv3 = uv * _Layer3_BaseMap_ST.xy + _Layer3_BaseMap_ST.zw;
                    half3 alb3, nrm3; half a3, met3, sm3, occ3, h3;
                    SampleLayerPBR(
                        uv3, posWS, normalWS,
                        TEXTURE2D_ARGS(_Layer3_BaseMap, sampler_LinearRepeat),
                        TEXTURE2D_ARGS(_Layer3_BumpMap, sampler_LinearRepeat),
                        TEXTURE2D_ARGS(_Layer3_MetallicGlossMap, sampler_LinearRepeat),
                        TEXTURE2D_ARGS(_Layer3_ParallaxMap, sampler_LinearRepeat),
                        TEXTURE2D_ARGS(_Layer3_OcclusionMap, sampler_LinearRepeat),
                        _Layer3_BaseColor, _Layer3_Metallic, _Layer3_Smoothness, _Layer3_BumpScale, _Layer3_OcclusionStrength,
                        alb3, a3, met3, sm3, nrm3, occ3, h3
                    );
                    half m3 = ComputeHeightMask(activeHeight, h3, masks.b, _MaskSharpness);
                    alb = lerp(alb, alb3, m3);
                    alpha = lerp(alpha, a3, m3);
                    met = lerp(met, met3, m3);
                    sm = lerp(sm, sm3, m3);
                    nrm = normalize(lerp(nrm, nrm3, m3));
                    occ = lerp(occ, occ3, m3);
                }
            }

        #if defined(_MASKMAP)
            alpha *= masks.a;
        #endif
            outSurfaceData.alpha = AlphaDiscard(alpha, _Cutoff);
            outSurfaceData.albedo = AlphaModulate(alb, outSurfaceData.alpha);
            outSurfaceData.metallic = met;
            outSurfaceData.specular = half3(0.0, 0.0, 0.0);
            outSurfaceData.smoothness = sm;
            outSurfaceData.normalTS = nrm;
            outSurfaceData.occlusion = occ;
            outSurfaceData.emission = SampleEmission(uv, _EmissionColor.rgb, TEXTURE2D_ARGS(_EmissionMap, sampler_EmissionMap));
            outSurfaceData.clearCoatMask = half(0.0);
            outSurfaceData.clearCoatSmoothness = half(0.0);
        }

        inline void InitializeStandardLitSurfaceData(float2 uv, out SurfaceData outSurfaceData)
        {
            InitializeLayeredLitSurfaceData(uv, g_OneClickPosWS, g_OneClickNrmWS, g_OneClickVtxCol, outSurfaceData);
        }
        ENDHLSL

        Pass
        {
            Name "ForwardLit"
            Tags { "LightMode" = "UniversalForward" }

            Blend[_SrcBlend][_DstBlend], [_SrcBlendAlpha][_DstBlendAlpha]
            ZWrite[_ZWrite]
            Cull[_Cull]
            AlphaToMask[_AlphaToMask]

            HLSLPROGRAM
            #pragma target 3.5
            #pragma vertex OneClickForwardVertex
            #pragma fragment OneClickForwardFragment

            #pragma shader_feature_local _NORMALMAP
            #pragma shader_feature_local _PARALLAXMAP
            #pragma shader_feature_local _RECEIVE_SHADOWS_OFF
            #pragma shader_feature_local_fragment _SURFACE_TYPE_TRANSPARENT
            #pragma shader_feature_local_fragment _ALPHATEST_ON
            #pragma shader_feature_local_fragment _ _ALPHAPREMULTIPLY_ON _ALPHAMODULATE_ON
            #pragma shader_feature_local_fragment _EMISSION
            #pragma shader_feature_local_fragment _METALLICSPECGLOSSMAP
            #pragma shader_feature_local_fragment _OCCLUSIONMAP
            #pragma shader_feature_local_fragment _MASKMAP
            #pragma shader_feature_local_fragment _SEPARATE_MASKS
            #pragma shader_feature_local_fragment _HEIGHTBLEND
            #pragma shader_feature_local _TRIPLANAR
            #pragma shader_feature_local _SLOPE_MASK
            #pragma shader_feature_local _VERTEX_COLOR_MASK

            #pragma multi_compile _ _MAIN_LIGHT_SHADOWS _MAIN_LIGHT_SHADOWS_CASCADE _MAIN_LIGHT_SHADOWS_SCREEN
            #pragma multi_compile _ _ADDITIONAL_LIGHTS_VERTEX _ADDITIONAL_LIGHTS
            #pragma multi_compile _ EVALUATE_SH_MIXED EVALUATE_SH_VERTEX
            #pragma multi_compile_fragment _ _ADDITIONAL_LIGHT_SHADOWS
            #pragma multi_compile_fragment _ _REFLECTION_PROBE_BLENDING
            #pragma multi_compile_fragment _ _REFLECTION_PROBE_BOX_PROJECTION
            #pragma multi_compile_fragment _ _REFLECTION_PROBE_ATLAS
            #pragma multi_compile_fragment _ _SHADOWS_SOFT _SHADOWS_SOFT_LOW _SHADOWS_SOFT_MEDIUM _SHADOWS_SOFT_HIGH
            #pragma multi_compile_fragment _ _SCREEN_SPACE_OCCLUSION
            #pragma multi_compile_fragment _ _SCREEN_SPACE_IRRADIANCE
            #pragma multi_compile_fragment _ _DBUFFER_MRT1 _DBUFFER_MRT2 _DBUFFER_MRT3
            #pragma multi_compile_fragment _ _LIGHT_COOKIES
            #pragma multi_compile _ _LIGHT_LAYERS
            #pragma multi_compile _ _CLUSTER_LIGHT_LOOP
            #include_with_pragmas "Packages/com.unity.render-pipelines.core/ShaderLibrary/FoveatedRenderingKeywords.hlsl"
            #include_with_pragmas "Packages/com.unity.render-pipelines.universal/ShaderLibrary/RenderingLayers.hlsl"

            #pragma multi_compile _ LIGHTMAP_SHADOW_MIXING
            #pragma multi_compile _ SHADOWS_SHADOWMASK
            #pragma multi_compile _ DIRLIGHTMAP_COMBINED
            #pragma multi_compile _ LIGHTMAP_ON
            #pragma multi_compile_fragment _ LIGHTMAP_BICUBIC_SAMPLING
            #pragma multi_compile_fragment _ REFLECTION_PROBE_ROTATION
            #pragma multi_compile _ DYNAMICLIGHTMAP_ON
            #pragma multi_compile _ USE_LEGACY_LIGHTMAPS
            #pragma multi_compile _ LOD_FADE_CROSSFADE
            #pragma multi_compile_fragment _ DEBUG_DISPLAY
            #include_with_pragmas "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Fog.hlsl"
            #include_with_pragmas "Packages/com.unity.render-pipelines.universal/ShaderLibrary/ProbeVolumeVariants.hlsl"

            #pragma multi_compile_instancing
            #pragma instancing_options renderinglayer

            #include "Packages/com.unity.render-pipelines.universal/Shaders/LitForwardPass.hlsl"

            struct OneClickForwardAttributes
            {
                float4 positionOS   : POSITION;
                float3 normalOS     : NORMAL;
                float4 tangentOS    : TANGENT;
                float2 texcoord     : TEXCOORD0;
                float2 staticLightmapUV   : TEXCOORD1;
                float2 dynamicLightmapUV  : TEXCOORD2;
                half4  color        : COLOR;
                UNITY_VERTEX_INPUT_INSTANCE_ID
            };

            struct OneClickForwardVaryings
            {
                float2 uv                       : TEXCOORD0;
            #if defined(REQUIRES_WORLD_SPACE_POS_INTERPOLATOR)
                float3 positionWS               : TEXCOORD1;
            #endif
                float3 normalWS                 : TEXCOORD2;
            #if defined(REQUIRES_WORLD_SPACE_TANGENT_INTERPOLATOR)
                half4 tangentWS                 : TEXCOORD3;
            #endif
            #ifdef _ADDITIONAL_LIGHTS_VERTEX
                half4 fogFactorAndVertexLight   : TEXCOORD5;
            #else
                half  fogFactor                 : TEXCOORD5;
            #endif
            #if defined(REQUIRES_VERTEX_SHADOW_COORD_INTERPOLATOR)
                float4 shadowCoord              : TEXCOORD6;
            #endif
            #if defined(REQUIRES_TANGENT_SPACE_VIEW_DIR_INTERPOLATOR)
                half3 viewDirTS                 : TEXCOORD7;
            #endif
                DECLARE_LIGHTMAP_OR_SH(staticLightmapUV, vertexSH, 8);
            #ifdef DYNAMICLIGHTMAP_ON
                float2  dynamicLightmapUV       : TEXCOORD9;
            #endif
            #ifdef USE_APV_PROBE_OCCLUSION
                float4 probeOcclusion           : TEXCOORD10;
            #endif
                half4  color                    : TEXCOORD11;
                float3 worldPos                 : TEXCOORD12;
                float4 positionCS               : SV_POSITION;
                UNITY_VERTEX_INPUT_INSTANCE_ID
                UNITY_VERTEX_OUTPUT_STEREO
            };

            OneClickForwardVaryings OneClickForwardVertex(OneClickForwardAttributes input)
            {
                Attributes baseAttr = (Attributes)0;
                baseAttr.positionOS = input.positionOS;
                baseAttr.normalOS = input.normalOS;
                baseAttr.tangentOS = input.tangentOS;
                baseAttr.texcoord = input.texcoord;
                baseAttr.staticLightmapUV = input.staticLightmapUV;
                baseAttr.dynamicLightmapUV = input.dynamicLightmapUV;
                #if defined(UNITY_INSTANCING_ENABLED) || defined(UNITY_PROCEDURAL_INSTANCING_ENABLED) || defined(UNITY_STEREO_INSTANCING_ENABLED)
                baseAttr.instanceID = input.instanceID;
                #endif

                Varyings bv = LitPassVertex(baseAttr);
                OneClickForwardVaryings o = (OneClickForwardVaryings)0;
                o.uv = bv.uv;
            #if defined(REQUIRES_WORLD_SPACE_POS_INTERPOLATOR)
                o.positionWS = bv.positionWS;
            #endif
                o.normalWS = bv.normalWS;
            #if defined(REQUIRES_WORLD_SPACE_TANGENT_INTERPOLATOR)
                o.tangentWS = bv.tangentWS;
            #endif
            #ifdef _ADDITIONAL_LIGHTS_VERTEX
                o.fogFactorAndVertexLight = bv.fogFactorAndVertexLight;
            #else
                o.fogFactor = bv.fogFactor;
            #endif
            #if defined(REQUIRES_VERTEX_SHADOW_COORD_INTERPOLATOR)
                o.shadowCoord = bv.shadowCoord;
            #endif
            #if defined(REQUIRES_TANGENT_SPACE_VIEW_DIR_INTERPOLATOR)
                o.viewDirTS = bv.viewDirTS;
            #endif
            #ifdef LIGHTMAP_ON
                o.staticLightmapUV = bv.staticLightmapUV;
            #else
                o.vertexSH = bv.vertexSH;
            #endif
            #ifdef DYNAMICLIGHTMAP_ON
                o.dynamicLightmapUV = bv.dynamicLightmapUV;
            #endif
            #ifdef USE_APV_PROBE_OCCLUSION
                o.probeOcclusion = bv.probeOcclusion;
            #endif
                o.color = input.color;
                o.worldPos = TransformObjectToWorld(input.positionOS.xyz);
                o.positionCS = bv.positionCS;
                #if defined(UNITY_INSTANCING_ENABLED) || defined(UNITY_PROCEDURAL_INSTANCING_ENABLED) || defined(UNITY_STEREO_INSTANCING_ENABLED)
                o.instanceID = bv.instanceID;
                #endif
                #if defined(UNITY_STEREO_INSTANCING_ENABLED)
                o.stereoTargetEyeIndexAsBlendIdx0 = bv.stereoTargetEyeIndexAsBlendIdx0;
                o.stereoTargetEyeIndexAsRTArrayIdx = bv.stereoTargetEyeIndexAsRTArrayIdx;
                #endif
                return o;
            }

            void OneClickForwardFragment(
                OneClickForwardVaryings input
                , out half4 outColor : SV_Target0
            #ifdef _WRITE_RENDERING_LAYERS
                , out uint outRenderingLayers : SV_Target1
            #endif
            )
            {
                g_OneClickPosWS = input.worldPos;
                g_OneClickNrmWS = half3(input.normalWS);
                g_OneClickVtxCol = input.color;

                Varyings bv = (Varyings)0;
                bv.uv = input.uv;
            #if defined(REQUIRES_WORLD_SPACE_POS_INTERPOLATOR)
                bv.positionWS = input.positionWS;
            #endif
                bv.normalWS = input.normalWS;
            #if defined(REQUIRES_WORLD_SPACE_TANGENT_INTERPOLATOR)
                bv.tangentWS = input.tangentWS;
            #endif
            #ifdef _ADDITIONAL_LIGHTS_VERTEX
                bv.fogFactorAndVertexLight = input.fogFactorAndVertexLight;
            #else
                bv.fogFactor = input.fogFactor;
            #endif
            #if defined(REQUIRES_VERTEX_SHADOW_COORD_INTERPOLATOR)
                bv.shadowCoord = input.shadowCoord;
            #endif
            #if defined(REQUIRES_TANGENT_SPACE_VIEW_DIR_INTERPOLATOR)
                bv.viewDirTS = input.viewDirTS;
            #endif
            #ifdef LIGHTMAP_ON
                bv.staticLightmapUV = input.staticLightmapUV;
            #else
                bv.vertexSH = input.vertexSH;
            #endif
            #ifdef DYNAMICLIGHTMAP_ON
                bv.dynamicLightmapUV = input.dynamicLightmapUV;
            #endif
            #ifdef USE_APV_PROBE_OCCLUSION
                bv.probeOcclusion = input.probeOcclusion;
            #endif
                bv.positionCS = input.positionCS;
                #if defined(UNITY_INSTANCING_ENABLED) || defined(UNITY_PROCEDURAL_INSTANCING_ENABLED) || defined(UNITY_STEREO_INSTANCING_ENABLED)
                bv.instanceID = input.instanceID;
                #endif
                #if defined(UNITY_STEREO_INSTANCING_ENABLED)
                bv.stereoTargetEyeIndexAsBlendIdx0 = input.stereoTargetEyeIndexAsBlendIdx0;
                bv.stereoTargetEyeIndexAsRTArrayIdx = input.stereoTargetEyeIndexAsRTArrayIdx;
                #endif

            #ifdef _WRITE_RENDERING_LAYERS
                LitPassFragment(bv, outColor, outRenderingLayers);
            #else
                LitPassFragment(bv, outColor);
            #endif
            }
            ENDHLSL
        }

        Pass
        {
            Name "ShadowCaster"
            Tags { "LightMode" = "ShadowCaster" }
            ZWrite On
            ZTest LEqual
            ColorMask 0
            Cull[_Cull]

            HLSLPROGRAM
            #pragma target 2.0
            #pragma vertex ShadowPassVertex
            #pragma fragment ShadowPassFragment
            #pragma shader_feature_local _ALPHATEST_ON
            #pragma multi_compile _ LOD_FADE_CROSSFADE
            #pragma multi_compile_vertex _ _CASTING_PUNCTUAL_LIGHT_SHADOW
            #pragma multi_compile_instancing
            #include "Packages/com.unity.render-pipelines.universal/Shaders/ShadowCasterPass.hlsl"
            ENDHLSL
        }

        Pass
        {
            Name "GBuffer"
            Tags { "LightMode" = "UniversalGBuffer" }
            ZWrite[_ZWrite]
            ZTest LEqual
            Cull[_Cull]

            HLSLPROGRAM
            #pragma target 4.5
            #pragma exclude_renderers gles3 glcore
            #pragma vertex OneClickGBufferVertex
            #pragma fragment OneClickGBufferFragment

            #pragma shader_feature_local _NORMALMAP
            #pragma shader_feature_local_fragment _ALPHATEST_ON
            #pragma shader_feature_local_fragment _EMISSION
            #pragma shader_feature_local_fragment _METALLICSPECGLOSSMAP
            #pragma shader_feature_local_fragment _OCCLUSIONMAP
            #pragma shader_feature_local _PARALLAXMAP
            #pragma shader_feature_local_fragment _MASKMAP
            #pragma shader_feature_local_fragment _SEPARATE_MASKS
            #pragma shader_feature_local_fragment _HEIGHTBLEND
            #pragma shader_feature_local _TRIPLANAR
            #pragma shader_feature_local _SLOPE_MASK
            #pragma shader_feature_local _VERTEX_COLOR_MASK
            #pragma shader_feature_local _RECEIVE_SHADOWS_OFF

            #pragma multi_compile _ _MAIN_LIGHT_SHADOWS _MAIN_LIGHT_SHADOWS_CASCADE _MAIN_LIGHT_SHADOWS_SCREEN
            #pragma multi_compile_fragment _ _REFLECTION_PROBE_BLENDING
            #pragma multi_compile_fragment _ _REFLECTION_PROBE_BOX_PROJECTION
            #pragma multi_compile_fragment _ _SHADOWS_SOFT _SHADOWS_SOFT_LOW _SHADOWS_SOFT_MEDIUM _SHADOWS_SOFT_HIGH
            #pragma multi_compile_fragment _ _DBUFFER_MRT1 _DBUFFER_MRT2 _DBUFFER_MRT3
            #pragma multi_compile_fragment _ _RENDER_PASS_ENABLED
            #pragma multi_compile _ _CLUSTER_LIGHT_LOOP
            #pragma multi_compile _ EVALUATE_SH_MIXED EVALUATE_SH_VERTEX
            #include_with_pragmas "Packages/com.unity.render-pipelines.core/ShaderLibrary/FoveatedRenderingKeywords.hlsl"
            #include_with_pragmas "Packages/com.unity.render-pipelines.universal/ShaderLibrary/RenderingLayers.hlsl"

            #pragma multi_compile _ LIGHTMAP_SHADOW_MIXING
            #pragma multi_compile _ SHADOWS_SHADOWMASK
            #pragma multi_compile _ DIRLIGHTMAP_COMBINED
            #pragma multi_compile _ LIGHTMAP_ON
            #pragma multi_compile_fragment _ LIGHTMAP_BICUBIC_SAMPLING
            #pragma multi_compile_fragment _ REFLECTION_PROBE_ROTATION
            #pragma multi_compile _ DYNAMICLIGHTMAP_ON
            #pragma multi_compile _ USE_LEGACY_LIGHTMAPS
            #pragma multi_compile _ LOD_FADE_CROSSFADE
            #pragma multi_compile_fragment _ _GBUFFER_NORMALS_OCT
            #pragma multi_compile_fragment _ _SCREEN_SPACE_IRRADIANCE
            #include_with_pragmas "Packages/com.unity.render-pipelines.universal/ShaderLibrary/ProbeVolumeVariants.hlsl"

            #pragma multi_compile_instancing
            #pragma instancing_options renderinglayer

            #include "Packages/com.unity.render-pipelines.universal/Shaders/LitGBufferPass.hlsl"
            #include_with_pragmas "Packages/com.unity.render-pipelines.universal/ShaderLibrary/GBufferOutputFormat.hlsl"

            struct OneClickGBufferAttributes
            {
                float4 positionOS   : POSITION;
                float3 normalOS     : NORMAL;
                float4 tangentOS    : TANGENT;
                float2 texcoord     : TEXCOORD0;
                float2 staticLightmapUV   : TEXCOORD1;
                float2 dynamicLightmapUV  : TEXCOORD2;
                half4  color        : COLOR;
                UNITY_VERTEX_INPUT_INSTANCE_ID
            };

            struct OneClickGBufferVaryings
            {
                float2 uv                       : TEXCOORD0;
            #if defined(REQUIRES_WORLD_SPACE_POS_INTERPOLATOR)
                float3 positionWS               : TEXCOORD1;
            #endif
                half3 normalWS                  : TEXCOORD2;
            #if defined(REQUIRES_WORLD_SPACE_TANGENT_INTERPOLATOR)
                half4 tangentWS                 : TEXCOORD3;
            #endif
            #ifdef _ADDITIONAL_LIGHTS_VERTEX
                half3 vertexLighting            : TEXCOORD4;
            #endif
            #if defined(REQUIRES_VERTEX_SHADOW_COORD_INTERPOLATOR)
                float4 shadowCoord              : TEXCOORD5;
            #endif
            #if defined(REQUIRES_TANGENT_SPACE_VIEW_DIR_INTERPOLATOR)
                half3 viewDirTS                 : TEXCOORD6;
            #endif
                DECLARE_LIGHTMAP_OR_SH(staticLightmapUV, vertexSH, 7);
            #ifdef DYNAMICLIGHTMAP_ON
                float2  dynamicLightmapUV       : TEXCOORD8;
            #endif
            #ifdef USE_APV_PROBE_OCCLUSION
                float4 probeOcclusion           : TEXCOORD9;
            #endif
                half4  color                    : TEXCOORD10;
                float3 worldPos                 : TEXCOORD11;
                float4 positionCS               : SV_POSITION;
                UNITY_VERTEX_INPUT_INSTANCE_ID
                UNITY_VERTEX_OUTPUT_STEREO
            };

            OneClickGBufferVaryings OneClickGBufferVertex(OneClickGBufferAttributes input)
            {
                Attributes baseAttr = (Attributes)0;
                baseAttr.positionOS = input.positionOS;
                baseAttr.normalOS = input.normalOS;
                baseAttr.tangentOS = input.tangentOS;
                baseAttr.texcoord = input.texcoord;
                baseAttr.staticLightmapUV = input.staticLightmapUV;
                baseAttr.dynamicLightmapUV = input.dynamicLightmapUV;
                #if defined(UNITY_INSTANCING_ENABLED) || defined(UNITY_PROCEDURAL_INSTANCING_ENABLED) || defined(UNITY_STEREO_INSTANCING_ENABLED)
                baseAttr.instanceID = input.instanceID;
                #endif

                Varyings bv = LitGBufferPassVertex(baseAttr);
                OneClickGBufferVaryings o = (OneClickGBufferVaryings)0;
                o.uv = bv.uv;
            #if defined(REQUIRES_WORLD_SPACE_POS_INTERPOLATOR)
                o.positionWS = bv.positionWS;
            #endif
                o.normalWS = bv.normalWS;
            #if defined(REQUIRES_WORLD_SPACE_TANGENT_INTERPOLATOR)
                o.tangentWS = bv.tangentWS;
            #endif
            #ifdef _ADDITIONAL_LIGHTS_VERTEX
                o.vertexLighting = bv.vertexLighting;
            #endif
            #if defined(REQUIRES_VERTEX_SHADOW_COORD_INTERPOLATOR)
                o.shadowCoord = bv.shadowCoord;
            #endif
            #if defined(REQUIRES_TANGENT_SPACE_VIEW_DIR_INTERPOLATOR)
                o.viewDirTS = bv.viewDirTS;
            #endif
            #ifdef LIGHTMAP_ON
                o.staticLightmapUV = bv.staticLightmapUV;
            #else
                o.vertexSH = bv.vertexSH;
            #endif
            #ifdef DYNAMICLIGHTMAP_ON
                o.dynamicLightmapUV = bv.dynamicLightmapUV;
            #endif
            #ifdef USE_APV_PROBE_OCCLUSION
                o.probeOcclusion = bv.probeOcclusion;
            #endif
                o.color = input.color;
                o.worldPos = TransformObjectToWorld(input.positionOS.xyz);
                o.positionCS = bv.positionCS;
                #if defined(UNITY_INSTANCING_ENABLED) || defined(UNITY_PROCEDURAL_INSTANCING_ENABLED) || defined(UNITY_STEREO_INSTANCING_ENABLED)
                o.instanceID = bv.instanceID;
                #endif
                #if defined(UNITY_STEREO_INSTANCING_ENABLED)
                o.stereoTargetEyeIndexAsBlendIdx0 = bv.stereoTargetEyeIndexAsBlendIdx0;
                o.stereoTargetEyeIndexAsRTArrayIdx = bv.stereoTargetEyeIndexAsRTArrayIdx;
                #endif
                return o;
            }

            GBufferFragOutput OneClickGBufferFragment(OneClickGBufferVaryings input)
            {
                g_OneClickPosWS = input.worldPos;
                g_OneClickNrmWS = input.normalWS;
                g_OneClickVtxCol = input.color;

                Varyings bv = (Varyings)0;
                bv.uv = input.uv;
            #if defined(REQUIRES_WORLD_SPACE_POS_INTERPOLATOR)
                bv.positionWS = input.positionWS;
            #endif
                bv.normalWS = input.normalWS;
            #if defined(REQUIRES_WORLD_SPACE_TANGENT_INTERPOLATOR)
                bv.tangentWS = input.tangentWS;
            #endif
            #ifdef _ADDITIONAL_LIGHTS_VERTEX
                bv.vertexLighting = input.vertexLighting;
            #endif
            #if defined(REQUIRES_VERTEX_SHADOW_COORD_INTERPOLATOR)
                bv.shadowCoord = input.shadowCoord;
            #endif
            #if defined(REQUIRES_TANGENT_SPACE_VIEW_DIR_INTERPOLATOR)
                bv.viewDirTS = input.viewDirTS;
            #endif
            #ifdef LIGHTMAP_ON
                bv.staticLightmapUV = input.staticLightmapUV;
            #else
                bv.vertexSH = input.vertexSH;
            #endif
            #ifdef DYNAMICLIGHTMAP_ON
                bv.dynamicLightmapUV = input.dynamicLightmapUV;
            #endif
            #ifdef USE_APV_PROBE_OCCLUSION
                bv.probeOcclusion = input.probeOcclusion;
            #endif
                bv.positionCS = input.positionCS;
                #if defined(UNITY_INSTANCING_ENABLED) || defined(UNITY_PROCEDURAL_INSTANCING_ENABLED) || defined(UNITY_STEREO_INSTANCING_ENABLED)
                bv.instanceID = input.instanceID;
                #endif
                #if defined(UNITY_STEREO_INSTANCING_ENABLED)
                bv.stereoTargetEyeIndexAsBlendIdx0 = input.stereoTargetEyeIndexAsBlendIdx0;
                bv.stereoTargetEyeIndexAsRTArrayIdx = input.stereoTargetEyeIndexAsRTArrayIdx;
                #endif

                return LitGBufferPassFragment(bv);
            }
            ENDHLSL
        }

        Pass
        {
            Name "DepthOnly"
            Tags { "LightMode" = "DepthOnly" }
            ZWrite On
            ColorMask R
            Cull[_Cull]

            HLSLPROGRAM
            #pragma target 2.0
            #pragma vertex DepthOnlyVertex
            #pragma fragment DepthOnlyFragment
            #pragma shader_feature_local _ALPHATEST_ON
            #pragma multi_compile _ LOD_FADE_CROSSFADE
            #pragma multi_compile_instancing
            #include "Packages/com.unity.render-pipelines.universal/Shaders/DepthOnlyPass.hlsl"
            ENDHLSL
        }

        Pass
        {
            Name "DepthNormals"
            Tags { "LightMode" = "DepthNormals" }
            ZWrite On
            Cull[_Cull]

            HLSLPROGRAM
            #pragma target 3.5
            #pragma vertex DepthNormalsVertex
            #pragma fragment DepthNormalsFragment
            #pragma shader_feature_local _NORMALMAP
            #pragma shader_feature_local _PARALLAXMAP
            #pragma shader_feature_local _ALPHATEST_ON
            #pragma shader_feature_local_fragment _MASKMAP
            #pragma shader_feature_local_fragment _SEPARATE_MASKS
            #pragma shader_feature_local_fragment _HEIGHTBLEND
            #pragma multi_compile _ LOD_FADE_CROSSFADE
            #include_with_pragmas "Packages/com.unity.render-pipelines.universal/ShaderLibrary/RenderingLayers.hlsl"
            #pragma multi_compile_instancing
            #include "Packages/com.unity.render-pipelines.universal/Shaders/LitDepthNormalsPass.hlsl"
            ENDHLSL
        }

        Pass
        {
            Name "Meta"
            Tags { "LightMode" = "Meta" }
            Cull Off

            HLSLPROGRAM
            #pragma target 2.0
            #pragma vertex UniversalVertexMeta
            #pragma fragment UniversalFragmentMetaLit
            #pragma shader_feature_local_fragment _EMISSION
            #pragma shader_feature_local_fragment _METALLICSPECGLOSSMAP
            #pragma shader_feature_local_fragment _ALPHATEST_ON
            #pragma shader_feature_local_fragment _MASKMAP
            #pragma shader_feature_local_fragment _SEPARATE_MASKS
            #pragma shader_feature_local_fragment _HEIGHTBLEND
            #pragma shader_feature EDITOR_VISUALIZATION
            #include "Packages/com.unity.render-pipelines.universal/Shaders/LitMetaPass.hlsl"
            ENDHLSL
        }
    }

    FallBack "Universal Render Pipeline/Lit"
}
