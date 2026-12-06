// 1Click Unity 6 — Editor/OneClickShaderGraphBuilder.cs
// =========================================================
// Programmatically generates an editable URP Lit .shadergraph asset purely via
// Reflection against UnityEditor.ShaderGraph & UniversalTarget (when installed),
// supporting per-layer animated UV panning, dual counter-scrolling normals,
// Flipbook texture-sheet nodes, SceneDepth intersection masks, Triplanar nodes,
// full layered PBR blending, and default material property binding.

#if UNITY_EDITOR
using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using UnityEditor;
using UnityEngine;

namespace OneClick
{
    public static class OneClickShaderGraphBuilder
    {
        static Type _tGraphData;
        static Type _tTarget;
        static Type _tUniversalTarget;
        static Type _tUniversalLitSubTarget;
        static Type _tBlockFieldDescriptor;
        static Type _tVertexDescription;
        static Type _tSurfaceDescription;
        static Type _tCategoryData;
        static Type _tFileUtilities;
        static Type _tTex2DProp;
        static Type _tVec2Prop;
        static Type _tVec1Prop;
        static Type _tPropNode;
        static Type _tSampleTex2D;
        static Type _tTriplanarNode;
        static Type _tTilingOffsetNode;
        static Type _tTimeNode;
        static Type _tAddNode;
        static Type _tMultiplyNode;
        static Type _tLerpNode;
        static Type _tSplitNode;
        static Type _tSceneDepthNode;
        static Type _tDepthModeEnum;
        static Type _tScreenPosNode;
        static Type _tScreenSpaceEnum;
        static Type _tFlipbookNode;
        static Type _tNormalBlendNode;
        static Type _tNormalBlendModeEnum;
        static Type _tSubtractNode;
        static Type _tDivideNode;
        static Type _tSaturateNode;
        static Type _tOneMinusNode;
        static Type _tMaximumNode;
        static Type _tColorProp;
        static Type _tMaterialSlot;
        static Type _tBlockNode;
        static Type _tShaderInput;
        static Type _tAbstractNode;
        static Type _tTexTypeEnum;
        static Type _tCoordSpaceEnum;
        static Type _tDefaultTexEnum;

        static bool _resolved;
        static bool _available;

        public static bool IsShaderGraphAvailable()
        {
            if (_resolved) return _available;
            _resolved = true;

            _tGraphData            = FindType("UnityEditor.ShaderGraph.GraphData, Unity.ShaderGraph.Editor");
            _tTarget               = FindType("UnityEditor.ShaderGraph.Target, Unity.ShaderGraph.Editor");
            _tUniversalTarget      = FindType("UnityEditor.Rendering.Universal.ShaderGraph.UniversalTarget, Unity.RenderPipelines.Universal.Editor");
            _tUniversalLitSubTarget= FindType("UnityEditor.Rendering.Universal.ShaderGraph.UniversalLitSubTarget, Unity.RenderPipelines.Universal.Editor");
            _tBlockFieldDescriptor = FindType("UnityEditor.ShaderGraph.BlockFieldDescriptor, Unity.ShaderGraph.Editor");
            _tVertexDescription    = FindType("UnityEditor.ShaderGraph.BlockFields+VertexDescription, Unity.ShaderGraph.Editor");
            _tSurfaceDescription   = FindType("UnityEditor.ShaderGraph.BlockFields+SurfaceDescription, Unity.ShaderGraph.Editor");
            _tCategoryData         = FindType("UnityEditor.ShaderGraph.CategoryData, Unity.ShaderGraph.Editor");
            _tFileUtilities        = FindType("UnityEditor.ShaderGraph.FileUtilities, Unity.ShaderGraph.Editor");
            _tTex2DProp            = FindType("UnityEditor.ShaderGraph.Internal.Texture2DShaderProperty, Unity.ShaderGraph.Editor");
            _tVec2Prop             = FindType("UnityEditor.ShaderGraph.Internal.Vector2ShaderProperty, Unity.ShaderGraph.Editor");
            _tVec1Prop             = FindType("UnityEditor.ShaderGraph.Internal.Vector1ShaderProperty, Unity.ShaderGraph.Editor");
            _tPropNode             = FindType("UnityEditor.ShaderGraph.PropertyNode, Unity.ShaderGraph.Editor");
            _tSampleTex2D          = FindType("UnityEditor.ShaderGraph.SampleTexture2DNode, Unity.ShaderGraph.Editor");
            _tTriplanarNode        = FindType("UnityEditor.ShaderGraph.TriplanarNode, Unity.ShaderGraph.Editor");
            _tTilingOffsetNode     = FindType("UnityEditor.ShaderGraph.TilingAndOffsetNode, Unity.ShaderGraph.Editor");
            _tTimeNode             = FindType("UnityEditor.ShaderGraph.TimeNode, Unity.ShaderGraph.Editor");
            _tAddNode              = FindType("UnityEditor.ShaderGraph.AddNode, Unity.ShaderGraph.Editor");
            _tMultiplyNode         = FindType("UnityEditor.ShaderGraph.MultiplyNode, Unity.ShaderGraph.Editor");
            _tLerpNode             = FindType("UnityEditor.ShaderGraph.LerpNode, Unity.ShaderGraph.Editor");
            _tSplitNode            = FindType("UnityEditor.ShaderGraph.SplitNode, Unity.ShaderGraph.Editor");
            _tSceneDepthNode       = FindType("UnityEditor.ShaderGraph.SceneDepthNode, Unity.ShaderGraph.Editor");
            _tDepthModeEnum        = FindType("UnityEditor.ShaderGraph.DepthSamplingMode, Unity.ShaderGraph.Editor");
            _tScreenPosNode        = FindType("UnityEditor.ShaderGraph.ScreenPositionNode, Unity.ShaderGraph.Editor");
            _tScreenSpaceEnum      = FindType("UnityEditor.ShaderGraph.ScreenSpaceType, Unity.ShaderGraph.Editor");
            _tFlipbookNode         = FindType("UnityEditor.ShaderGraph.FlipbookNode, Unity.ShaderGraph.Editor");
            _tNormalBlendNode      = FindType("UnityEditor.ShaderGraph.NormalBlendNode, Unity.ShaderGraph.Editor");
            _tNormalBlendModeEnum  = FindType("UnityEditor.ShaderGraph.NormalBlendMode, Unity.ShaderGraph.Editor");
            _tSubtractNode         = FindType("UnityEditor.ShaderGraph.SubtractNode, Unity.ShaderGraph.Editor");
            _tDivideNode           = FindType("UnityEditor.ShaderGraph.DivideNode, Unity.ShaderGraph.Editor");
            _tSaturateNode         = FindType("UnityEditor.ShaderGraph.SaturateNode, Unity.ShaderGraph.Editor");
            _tOneMinusNode         = FindType("UnityEditor.ShaderGraph.OneMinusNode, Unity.ShaderGraph.Editor");
            _tMaximumNode          = FindType("UnityEditor.ShaderGraph.MaximumNode, Unity.ShaderGraph.Editor");
            _tColorProp            = FindType("UnityEditor.ShaderGraph.Internal.ColorShaderProperty, Unity.ShaderGraph.Editor");
            _tMaterialSlot         = FindType("UnityEditor.ShaderGraph.MaterialSlot, Unity.ShaderGraph.Editor");
            _tBlockNode            = FindType("UnityEditor.ShaderGraph.BlockNode, Unity.ShaderGraph.Editor");
            _tShaderInput          = FindType("UnityEditor.ShaderGraph.Internal.ShaderInput, Unity.ShaderGraph.Editor");
            _tAbstractNode         = FindType("UnityEditor.ShaderGraph.AbstractMaterialNode, Unity.ShaderGraph.Editor");
            _tTexTypeEnum          = FindType("UnityEditor.ShaderGraph.TextureType, Unity.ShaderGraph.Editor");
            _tCoordSpaceEnum       = FindType("UnityEditor.ShaderGraph.CoordinateSpace, Unity.ShaderGraph.Editor");
            _tDefaultTexEnum       = FindType("UnityEditor.ShaderGraph.Internal.Texture2DShaderProperty+DefaultType, Unity.ShaderGraph.Editor");

            _available = _tGraphData != null
                      && _tTarget != null
                      && _tUniversalTarget != null
                      && _tUniversalLitSubTarget != null
                      && _tBlockFieldDescriptor != null
                      && _tVertexDescription != null
                      && _tSurfaceDescription != null
                      && _tCategoryData != null
                      && _tFileUtilities != null
                      && _tTex2DProp != null
                      && _tPropNode != null
                      && _tSampleTex2D != null
                      && _tBlockNode != null;

            return _available;
        }

        static Type FindType(string assemblyQualified)
        {
            var t = Type.GetType(assemblyQualified, false);
            if (t != null) return t;
            string fullName = assemblyQualified.Split(',')[0].Trim();
            foreach (var asm in AppDomain.CurrentDomain.GetAssemblies())
            {
                t = asm.GetType(fullName, false);
                if (t != null) return t;
            }
            return null;
        }

        static object CreateInstance(Type t) => Activator.CreateInstance(t, true);

        static void SetProp(object target, string propName, object value)
        {
            if (target == null) return;
            var pi = target.GetType().GetProperty(propName, BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic);
            if (pi != null && pi.CanWrite) pi.SetValue(target, value);
        }

        static object GetProp(object target, string propName)
        {
            if (target == null) return null;
            var pi = target.GetType().GetProperty(propName, BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic);
            return pi != null ? pi.GetValue(target) : null;
        }

        static void CallMethod(object target, string name, params object[] args)
        {
            if (target == null) return;
            var t = target.GetType();
            var methods = t.GetMethods(BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic);
            foreach (var m in methods)
            {
                if (m.Name != name || m.IsGenericMethodDefinition) continue;
                var ps = m.GetParameters();
                if (ps.Length >= args.Length)
                {
                    bool ok = true;
                    object[] invokeArgs = new object[ps.Length];
                    for (int i = 0; i < ps.Length; i++)
                    {
                        if (i < args.Length)
                        {
                            if (args[i] != null && !ps[i].ParameterType.IsInstanceOfType(args[i]))
                            { ok = false; break; }
                            invokeArgs[i] = args[i];
                        }
                        else if (ps[i].HasDefaultValue)
                        {
                            invokeArgs[i] = ps[i].DefaultValue;
                        }
                        else { ok = false; break; }
                    }
                    if (ok) { m.Invoke(target, invokeArgs); return; }
                }
            }
        }

        static void SetNodePosition(object node, float x, float y)
        {
            if (node == null) return;
            var pi = _tAbstractNode.GetProperty("drawState", BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic);
            if (pi == null) return;
            object ds = pi.GetValue(node);
            var posProp = ds.GetType().GetProperty("position", BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic);
            if (posProp != null)
            {
                posProp.SetValue(ds, new Rect(x, y, 0f, 0f));
                pi.SetValue(node, ds);
            }
        }

        static object GetSlotRef(object node, int slotId)
        {
            var mi = _tAbstractNode.GetMethod("GetSlotReference", BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic);
            return mi?.Invoke(node, new object[] { slotId });
        }

        static void Connect(object graph, MethodInfo connectMi, object fromNode, int fromSlot, object toNode, int toSlot)
        {
            if (fromNode == null || toNode == null || connectMi == null) return;
            object rFrom = GetSlotRef(fromNode, fromSlot);
            object rTo   = GetSlotRef(toNode, toSlot);
            if (rFrom != null && rTo != null)
                connectMi.Invoke(graph, new[] { rFrom, rTo });
        }

        static void SetSlotFloatValue(object node, int slotId, float val)
        {
            if (node == null || _tAbstractNode == null || _tMaterialSlot == null) return;
            foreach (var m in _tAbstractNode.GetMethods(BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic))
            {
                if (m.Name != "FindSlot" || !m.IsGenericMethodDefinition || m.GetParameters().Length != 1) continue;
                object slot = m.MakeGenericMethod(_tMaterialSlot).Invoke(node, new object[] { slotId });
                if (slot != null) SetProp(slot, "value", val);
                return;
            }
        }

        /// <summary>
        /// Generate an editable URP Lit .shadergraph at <texFolderRel>/<safeMat>.shadergraph
        /// via Reflection, wiring per-layer UV panning, Flipbook sheets, dual normal blending,
        /// SceneDepth shoreline intersection masks, Triplanar projection, and full layered PBR blends.
        /// </summary>
        public static Shader TryBuildShaderGraph(
            string texFolderRel,
            string safeMat,
            OneClickMaterialDetail detail,
            OneClickManifest manifest,
            Texture2D albedoTex,
            Texture2D normalTex,
            Texture2D msTex,
            Texture2D occTex,
            Texture2D emiTex,
            Texture2D maskTex,
            Texture2D layer1AlbedoTex,
            Texture2D layer1NormalTex = null,
            Texture2D layer1MsTex = null)
        {
            if (!IsShaderGraphAvailable())
            {
                Debug.LogWarning("[1Click] com.unity.shadergraph / URP Editor assemblies not found; skipping ShaderGraph generation.");
                return null;
            }

            try
            {
                // 1. Target setup (UniversalTarget + UniversalLitSubTarget)
                object target = CreateInstance(_tUniversalTarget);
                CallMethod(target, "TrySetActiveSubTarget", _tUniversalLitSubTarget);

                Array targetsArr = Array.CreateInstance(_tTarget, 1);
                targetsArr.SetValue(target, 0);

                // Alpha clip / transparency configuration if present
                string alphaMode = detail != null && !string.IsNullOrEmpty(detail.alpha_mode)
                    ? detail.alpha_mode
                    : (manifest?.alpha_mode ?? "opaque");
                if (alphaMode == "cutout")
                    SetProp(target, "alphaClip", true);
                else if (alphaMode == "transparent")
                {
                    Type surfEnum = FindType("UnityEditor.Rendering.Universal.ShaderGraph.SurfaceType, Unity.RenderPipelines.Universal.Editor")
                                 ?? FindType("UnityEditor.ShaderGraph.SurfaceType, Unity.ShaderGraph.Editor");
                    if (surfEnum != null)
                        SetProp(target, "surfaceType", Enum.Parse(surfEnum, "Transparent"));
                    SetProp(target, "castShadows", false);
                }

                // 2. Collect Master Block descriptors
                var blockFields = new List<object>();
                void AddBlock(Type holder, string fieldName)
                {
                    var fi = holder.GetField(fieldName, BindingFlags.Static | BindingFlags.Public | BindingFlags.NonPublic);
                    object val = fi?.GetValue(null);
                    if (val != null) blockFields.Add(val);
                }

                AddBlock(_tVertexDescription, "Position");
                AddBlock(_tVertexDescription, "Normal");
                AddBlock(_tVertexDescription, "Tangent");
                AddBlock(_tSurfaceDescription, "BaseColor");
                AddBlock(_tSurfaceDescription, "NormalTS");
                AddBlock(_tSurfaceDescription, "Metallic");
                AddBlock(_tSurfaceDescription, "Smoothness");
                AddBlock(_tSurfaceDescription, "Emission");
                AddBlock(_tSurfaceDescription, "Occlusion");
                if (alphaMode == "cutout" || alphaMode == "transparent")
                    AddBlock(_tSurfaceDescription, "Alpha");
                if (alphaMode == "cutout")
                    AddBlock(_tSurfaceDescription, "AlphaClipThreshold");

                Array blockArr = Array.CreateInstance(_tBlockFieldDescriptor, blockFields.Count);
                for (int i = 0; i < blockFields.Count; i++)
                    blockArr.SetValue(blockFields[i], i);

                // 3. Construct GraphData
                object graph = CreateInstance(_tGraphData);
                CallMethod(graph, "AddContexts");
                var initOutMi = _tGraphData.GetMethod("InitializeOutputs", new[] { targetsArr.GetType(), blockArr.GetType() });
                initOutMi?.Invoke(graph, new object[] { targetsArr, blockArr });

                var defCatMi = _tCategoryData.GetMethod("DefaultCategory", BindingFlags.Static | BindingFlags.Public | BindingFlags.NonPublic);
                object defaultCat = defCatMi?.Invoke(null, new object[] { null });
                CallMethod(graph, "AddCategory", defaultCat);
                SetProp(graph, "path", "Shader Graphs");

                var connectMi = _tGraphData.GetMethod("Connect", BindingFlags.Instance | BindingFlags.Public);
                var addNodeMi = _tGraphData.GetMethod("AddNode", BindingFlags.Instance | BindingFlags.Public);
                var setRefMi  = _tShaderInput?.GetMethod("SetReferenceNameAndSanitizeForGraph",
                                    BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic);
                var insertCatMi = defaultCat?.GetType().GetMethod("InsertItemIntoCategory",
                                    BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic);

                object AddPropertyToGraph(object prop, string desiredRefName)
                {
                    CallMethod(graph, "AddGraphInput", prop, -1);
                    if (setRefMi != null && !string.IsNullOrEmpty(desiredRefName))
                        setRefMi.Invoke(prop, new object[] { graph, desiredRefName });
                    insertCatMi?.Invoke(defaultCat, new[] { prop, (object)(-1) });
                    return prop;
                }

                object AddNewNode(Type nodeType, float x, float y)
                {
                    if (nodeType == null) return null;
                    object nd = CreateInstance(nodeType);
                    SetNodePosition(nd, x, y);
                    addNodeMi?.Invoke(graph, new object[] { nd, true });
                    return nd;
                }

                object AddPropertyNode(object prop, float x, float y)
                {
                    object pn = AddNewNode(_tPropNode, x, y);
                    SetProp(pn, "property", prop);
                    return pn;
                }

                // Locate BlockNodes by matching descriptor object reference
                var getNodesGeneric = _tGraphData.GetMethod("GetNodes", Type.EmptyTypes)?.MakeGenericMethod(_tBlockNode);
                var blockMap = new Dictionary<object, object>();
                if (getNodesGeneric != null)
                {
                    foreach (object bn in (IEnumerable)getNodesGeneric.Invoke(graph, null))
                    {
                        object desc = GetProp(bn, "descriptor");
                        if (desc != null) blockMap[desc] = bn;
                    }
                }
                object FindBlock(string fieldName)
                {
                    var fi = _tSurfaceDescription.GetField(fieldName, BindingFlags.Static | BindingFlags.Public | BindingFlags.NonPublic);
                    object desc = fi?.GetValue(null);
                    return (desc != null && blockMap.TryGetValue(desc, out object bn)) ? bn : null;
                }

                // 4. Optional UV Animation / Flipbook / Depth Intersection / Dual Normal / Layered PBR Rig
                bool animUv = detail != null ? detail.has_uv_animation : (manifest != null && manifest.has_uv_animation);
                var layers = detail != null ? detail.layers : manifest?.layers;
                bool hasDepth = detail != null ? detail.has_depth_intersection : (manifest != null && manifest.has_depth_intersection);
                float rawDepthDist = detail != null ? detail.intersection_distance : (manifest != null ? manifest.intersection_distance : 0f);
                float depthDist = Mathf.Max(0.05f, rawDepthDist > 0f ? rawDepthDist : 0.5f);

                int[] fbGrid = detail != null ? detail.flipbook_grid : manifest?.flipbook_grid;
                bool hasFlipbook = fbGrid != null && fbGrid.Length >= 2 && (fbGrid[0] > 1 || fbGrid[1] > 1)
                                && _tFlipbookNode != null && _tTimeNode != null && _tMultiplyNode != null && _tVec1Prop != null;
                float rawFps = detail != null ? detail.flipbook_fps : (manifest != null ? manifest.flipbook_fps : 0f);
                float fbFps = rawFps > 0f ? rawFps : 12f;

                bool HasNonZeroPan(float[] p) => p != null && p.Length >= 2 && (Mathf.Abs(p[0]) >= 1e-4f || Mathf.Abs(p[1]) >= 1e-4f);
                bool HasCustomScale(float[] s) => s != null && s.Length >= 2 && (Mathf.Abs(s[0] - 1f) >= 1e-3f || Mathf.Abs(s[1] - 1f) >= 1e-3f);

                float[] l0LayerPan = (layers != null && layers.Length >= 1) ? layers[0]?.uv_pan_speed : null;
                float[] basePan    = HasNonZeroPan(l0LayerPan) ? l0LayerPan : (detail != null ? detail.uv_pan_speed : manifest?.uv_pan_speed);
                float[] l0Scale    = (layers != null && layers.Length >= 1) ? layers[0]?.uv_scale : null;
                float[] l1Pan      = (layers != null && layers.Length >= 2) ? layers[1]?.uv_pan_speed : null;
                float[] l1Scale    = (layers != null && layers.Length >= 2) ? layers[1]?.uv_scale : null;
                float[] n2Pan      = detail != null ? detail.normal2_pan_speed : manifest?.normal2_pan_speed;
                float[] n2Scale    = detail != null ? detail.normal2_uv_scale : manifest?.normal2_uv_scale;

                bool l0HasPan = HasNonZeroPan(basePan);
                bool l1HasPan = HasNonZeroPan(l1Pan);
                bool n2HasPan = HasNonZeroPan(n2Pan);
                if (animUv && !l0HasPan && !l1HasPan && !n2HasPan && !hasFlipbook)
                {
                    basePan = new[] { 0.1f, 0f };
                    l0HasPan = true;
                }

                bool anyDynamicUv = l0HasPan || l1HasPan || n2HasPan || hasFlipbook;
                bool multiMatMesh = manifest?.materials != null && manifest.materials.Length > 1;
                bool useTriplanar = (detail != null ? detail.triplanar : (manifest != null && manifest.triplanar))
                                 && _tTriplanarNode != null
                                 && !animUv && !anyDynamicUv && !hasDepth && !multiMatMesh;

                object AddVec2Prop(string dispName, string refName, float x, float y)
                {
                    if (_tVec2Prop == null) return null;
                    object prop = CreateInstance(_tVec2Prop);
                    SetProp(prop, "displayName", dispName);
                    SetProp(prop, "value", new Vector4(x, y, 0f, 0f));
                    return AddPropertyToGraph(prop, refName);
                }

                object AddFloatProp(string dispName, string refName, float val)
                {
                    if (_tVec1Prop == null) return null;
                    object prop = CreateInstance(_tVec1Prop);
                    SetProp(prop, "displayName", dispName);
                    SetProp(prop, "value", val);
                    return AddPropertyToGraph(prop, refName);
                }

                object AddColorProp(string dispName, string refName, Color col)
                {
                    if (_tColorProp == null) return null;
                    object prop = CreateInstance(_tColorProp);
                    SetProp(prop, "displayName", dispName);
                    SetProp(prop, "value", col);
                    return AddPropertyToGraph(prop, refName);
                }

                object sharedTimeNode = null;
                object EnsureTimeNode()
                {
                    if (sharedTimeNode == null && _tTimeNode != null)
                        sharedTimeNode = AddNewNode(_tTimeNode, -1320f, -180f);
                    return sharedTimeNode;
                }

                object fbFpsProp = null;
                object BuildUvRig(string dispName, string refName, float[] panArr, string tileDispName, string tileRefName, float[] scaleArr, bool enableFlipbook, float yPos, out int outSlot)
                {
                    outSlot = 0;
                    object uvNode = null;
                    bool hasPan = HasNonZeroPan(panArr);
                    bool hasScale = HasCustomScale(scaleArr);
                    if ((hasPan || hasScale) && _tTilingOffsetNode != null && _tVec2Prop != null)
                    {
                        float sx = hasScale ? scaleArr[0] : 1f;
                        float sy = hasScale ? scaleArr[1] : 1f;
                        object tileProp  = AddVec2Prop(tileDispName, tileRefName, sx, sy);
                        object tilePNode = AddPropertyNode(tileProp, -1080f, yPos - 110f);
                        object tileNode  = AddNewNode(_tTilingOffsetNode, -680f, yPos);
                        Connect(graph, connectMi, tilePNode, 0, tileNode, 1); // Tiling slot
                        if (hasPan && _tTimeNode != null && _tMultiplyNode != null)
                        {
                            object speedProp = AddVec2Prop(dispName, refName, panArr[0], panArr[1]);
                            object speedNode = AddPropertyNode(speedProp, -1080f, yPos);
                            object mulNode   = AddNewNode(_tMultiplyNode, -880f, yPos);
                            Connect(graph, connectMi, EnsureTimeNode(), 0, mulNode, 0);
                            Connect(graph, connectMi, speedNode, 0, mulNode, 1);
                            Connect(graph, connectMi, mulNode, 2, tileNode, 2); // Offset slot
                        }
                        uvNode = tileNode;
                        outSlot = 3;
                    }
                    if (enableFlipbook && hasFlipbook)
                    {
                        if (fbFpsProp == null)
                            fbFpsProp = AddFloatProp("Flipbook FPS", "_FlipbookFPS", fbFps);
                        object fpsNode  = AddPropertyNode(fbFpsProp, -1080f, yPos + 130f);
                        object mulNode  = AddNewNode(_tMultiplyNode, -880f, yPos + 130f);
                        object flipNode = AddNewNode(_tFlipbookNode, -660f, yPos + 130f);
                        SetSlotFloatValue(flipNode, 1, fbGrid[0]); // Width
                        SetSlotFloatValue(flipNode, 2, fbGrid[1]); // Height
                        if (uvNode != null)
                            Connect(graph, connectMi, uvNode, outSlot, flipNode, 0);
                        Connect(graph, connectMi, EnsureTimeNode(), 0, mulNode, 0);
                        Connect(graph, connectMi, fpsNode, 0, mulNode, 1);
                        Connect(graph, connectMi, mulNode, 2, flipNode, 3); // Tile slot
                        uvNode = flipNode;
                        outSlot = 4;
                    }
                    return uvNode;
                }

                object AddTextureSampler(
                    string dispName, string refName, Texture2D tex, string defaultKey,
                    bool isNormal, float yPos, object uvNode, int uvSlot,
                    out object propNode, out object sampleNode)
                {
                    propNode = null;
                    sampleNode = null;
                    if (tex == null) return null;

                    object texProp = CreateInstance(_tTex2DProp);
                    SetProp(texProp, "displayName", dispName);
                    object serTex = GetProp(texProp, "value");
                    SetProp(serTex, "texture", tex);
                    if (_tDefaultTexEnum != null && Enum.IsDefined(_tDefaultTexEnum, defaultKey))
                        SetProp(texProp, "defaultType", Enum.Parse(_tDefaultTexEnum, defaultKey));
                    AddPropertyToGraph(texProp, refName);

                    propNode = AddPropertyNode(texProp, -700f, yPos);

                    if (useTriplanar)
                    {
                        sampleNode = AddNewNode(_tTriplanarNode, -360f, yPos);
                        if (isNormal && _tTexTypeEnum != null)
                        {
                            SetProp(sampleNode, "textureType", Enum.Parse(_tTexTypeEnum, "Normal"));
                            if (_tCoordSpaceEnum != null && Enum.IsDefined(_tCoordSpaceEnum, "Tangent"))
                                SetProp(sampleNode, "normalOutputSpace", Enum.Parse(_tCoordSpaceEnum, "Tangent"));
                        }
                        Connect(graph, connectMi, propNode, 0, sampleNode, 1);
                    }
                    else
                    {
                        sampleNode = AddNewNode(_tSampleTex2D, -360f, yPos);
                        if (isNormal && _tTexTypeEnum != null)
                            SetProp(sampleNode, "textureType", Enum.Parse(_tTexTypeEnum, "Normal"));
                        Connect(graph, connectMi, propNode, 0, sampleNode, 1);
                        if (uvNode != null)
                            Connect(graph, connectMi, uvNode, uvSlot, sampleNode, 2);
                    }
                    return texProp;
                }

                object ResolveChannelNode(object srcNode, bool isTriplanarSample, int sampleSlot, int splitSlot, float yPos, out int outSlot)
                {
                    if (srcNode == null) { outSlot = 0; return null; }
                    if (!isTriplanarSample) { outSlot = sampleSlot; return srcNode; }
                    if (_tSplitNode == null) { outSlot = 0; return null; }
                    object sp = AddNewNode(_tSplitNode, -180f, yPos);
                    Connect(graph, connectMi, srcNode, 0, sp, 0);
                    outSlot = splitSlot;
                    return sp;
                }

                void ConnectChannel(object srcNode, bool isTriplanarSample, int sampleSlot, int splitSlot, object destNode, int destSlot, float yPos)
                {
                    if (destNode == null) return;
                    object cn = ResolveChannelNode(srcNode, isTriplanarSample, sampleSlot, splitSlot, yPos, out int cs);
                    if (cn != null) Connect(graph, connectMi, cn, cs, destNode, destSlot);
                }

                void WireBlendOrSingle(object aNode, int aSlot, object bNode, int bSlot, object maskNd, int maskSlt, object destNode, int destSlot, float xPos, float yPos)
                {
                    if (destNode == null) return;
                    if (aNode != null && bNode != null && maskNd != null && _tLerpNode != null)
                    {
                        object lerp = AddNewNode(_tLerpNode, xPos, yPos);
                        Connect(graph, connectMi, aNode, aSlot, lerp, 0);
                        Connect(graph, connectMi, bNode, bSlot, lerp, 1);
                        Connect(graph, connectMi, maskNd, maskSlt, lerp, 2);
                        Connect(graph, connectMi, lerp, 3, destNode, destSlot);
                    }
                    else if (aNode != null)
                    {
                        Connect(graph, connectMi, aNode, aSlot, destNode, destSlot);
                    }
                    else if (bNode != null)
                    {
                        Connect(graph, connectMi, bNode, bSlot, destNode, destSlot);
                    }
                }

                // Build Layer 0 UV rig and sample base PBR maps
                object l0UvNode = BuildUvRig("UV Pan Speed", "_UVPanSpeed", l0HasPan ? basePan : null, "UV Tiling", "_UVTiling", l0Scale, hasFlipbook, -260f, out int l0UvSlot);
                AddTextureSampler("Base Map", "_BaseMap", albedoTex, "White", false, -260f, l0UvNode, l0UvSlot, out _, out object albedoNode);
                AddTextureSampler("Normal Map", "_BumpMap", normalTex, "NormalMap", true, 40f, l0UvNode, l0UvSlot, out object normalPropNode, out object normalNode);
                AddTextureSampler("Metallic Smoothness", "_MetallicGlossMap", msTex, "Black", false, 340f, l0UvNode, l0UvSlot, out _, out object msNode);
                AddTextureSampler("Occlusion Map", "_OcclusionMap", occTex, "White", false, 640f, null, 0, out _, out object occNode);
                AddTextureSampler("Emission Map", "_EmissionMap", emiTex, "Black", false, 940f, l0UvNode, l0UvSlot, out _, out object emiNode);

                // Optional Dual Counter-Scrolling Normal Blend on Layer 0
                object l0NormalOut = normalNode;
                int l0NormalOutSlot = 0;
                if (normalNode != null && normalPropNode != null && n2HasPan && !useTriplanar && _tNormalBlendNode != null)
                {
                    object n2UvNode = BuildUvRig("Normal 2 UV Pan", "_Normal2_UVPan", n2Pan, "Normal 2 Tiling", "_Normal2_UVTiling", n2Scale, false, 180f, out int n2UvSlot);
                    if (n2UvNode != null)
                    {
                        object normal2Node = AddNewNode(_tSampleTex2D, -360f, 190f);
                        if (_tTexTypeEnum != null)
                            SetProp(normal2Node, "textureType", Enum.Parse(_tTexTypeEnum, "Normal"));
                        Connect(graph, connectMi, normalPropNode, 0, normal2Node, 1);
                        Connect(graph, connectMi, n2UvNode, n2UvSlot, normal2Node, 2);

                        object blendNd = AddNewNode(_tNormalBlendNode, -150f, 100f);
                        if (_tNormalBlendModeEnum != null && Enum.IsDefined(_tNormalBlendModeEnum, "Reoriented"))
                            SetProp(blendNd, "blendMode", Enum.Parse(_tNormalBlendModeEnum, "Reoriented"));
                        Connect(graph, connectMi, normalNode, 0, blendNd, 0);
                        Connect(graph, connectMi, normal2Node, 0, blendNd, 1);
                        l0NormalOut = blendNd;
                        l0NormalOutSlot = 2;
                    }
                }

                // Optional Texture Mask and SceneDepth Intersection Mask
                object texMaskOut = null;
                int texMaskOutSlot = 0;
                if (maskTex != null)
                {
                    AddTextureSampler("Mask Map", "_MaskMap", maskTex, "Black", false, -740f, null, 0, out _, out object maskNode);
                    texMaskOut = ResolveChannelNode(maskNode, useTriplanar, 4, 1, -740f, out texMaskOutSlot);
                }

                object depthMaskOut = null;
                int depthMaskOutSlot = 1;
                if (hasDepth && _tSceneDepthNode != null && _tScreenPosNode != null && _tSplitNode != null
                    && _tSubtractNode != null && _tDivideNode != null && _tSaturateNode != null
                    && _tOneMinusNode != null && _tVec1Prop != null)
                {
                    var rp = QualitySettings.renderPipeline != null
                        ? QualitySettings.renderPipeline
                        : UnityEngine.Rendering.GraphicsSettings.currentRenderPipeline;
                    if (rp != null)
                    {
                        var depthPi = rp.GetType().GetProperty("supportsCameraDepthTexture", BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic);
                        if (depthPi != null && depthPi.PropertyType == typeof(bool) && !(bool)depthPi.GetValue(rp))
                            Debug.LogWarning("[1Click] Active URP Asset has 'Depth Texture' disabled; enable 'Depth Texture' on the URP Pipeline Asset for SceneDepth intersection masks.");
                    }

                    object depthProp = AddFloatProp("Intersection Depth", "_IntersectionDepth", depthDist);
                    object sceneDepthNd = AddNewNode(_tSceneDepthNode, -1040f, -720f);
                    if (_tDepthModeEnum != null && Enum.IsDefined(_tDepthModeEnum, "Eye"))
                        SetProp(sceneDepthNd, "depthSamplingMode", Enum.Parse(_tDepthModeEnum, "Eye"));

                    object screenPosNd = AddNewNode(_tScreenPosNode, -1040f, -560f);
                    if (_tScreenSpaceEnum != null && Enum.IsDefined(_tScreenSpaceEnum, "Raw"))
                        SetProp(screenPosNd, "screenSpaceType", Enum.Parse(_tScreenSpaceEnum, "Raw"));

                    object screenSplitNd = AddNewNode(_tSplitNode, -820f, -560f);
                    Connect(graph, connectMi, screenPosNd, 0, screenSplitNd, 0);

                    object subNd = AddNewNode(_tSubtractNode, -620f, -660f);
                    Connect(graph, connectMi, sceneDepthNd, 1, subNd, 0);
                    Connect(graph, connectMi, screenSplitNd, 4, subNd, 1); // ScreenPos.w (eye depth)

                    object depthPropNd = AddPropertyNode(depthProp, -620f, -500f);
                    object divNd = AddNewNode(_tDivideNode, -430f, -610f);
                    Connect(graph, connectMi, subNd, 2, divNd, 0);
                    Connect(graph, connectMi, depthPropNd, 0, divNd, 1);

                    object satNd = AddNewNode(_tSaturateNode, -260f, -610f);
                    Connect(graph, connectMi, divNd, 2, satNd, 0);

                    object oneMinusNd = AddNewNode(_tOneMinusNode, -90f, -610f);
                    Connect(graph, connectMi, satNd, 1, oneMinusNd, 0);
                    depthMaskOut = oneMinusNd;
                    depthMaskOutSlot = 1;
                }

                object finalMaskNode = null;
                int finalMaskSlot = 0;
                if (texMaskOut != null && depthMaskOut != null && _tMaximumNode != null)
                {
                    object maxMaskNd = AddNewNode(_tMaximumNode, 70f, -660f);
                    Connect(graph, connectMi, texMaskOut, texMaskOutSlot, maxMaskNd, 0);
                    Connect(graph, connectMi, depthMaskOut, depthMaskOutSlot, maxMaskNd, 1);
                    finalMaskNode = maxMaskNd;
                    finalMaskSlot = 2;
                }
                else if (depthMaskOut != null)
                {
                    finalMaskNode = depthMaskOut;
                    finalMaskSlot = depthMaskOutSlot;
                }
                else if (texMaskOut != null)
                {
                    finalMaskNode = texMaskOut;
                    finalMaskSlot = texMaskOutSlot;
                }

                // Sample Layer 1 textures when a blend mask and Layer 1 map are available
                object l1AlbedoNode = null, l1NormalNode = null, l1MsNode = null;
                if (finalMaskNode != null && layer1AlbedoTex != null)
                {
                    int l1UvSlot = 0;
                    bool l1NeedUv = l1HasPan || HasCustomScale(l1Scale);
                    object l1UvNode = l1NeedUv ? BuildUvRig("Layer 1 UV Pan", "_Layer1_UVPan", l1Pan, "Layer 1 Tiling", "_Layer1_UVTiling", l1Scale, false, -460f, out l1UvSlot) : null;
                    AddTextureSampler("Layer 1 Base Map", "_Layer1_BaseMap", layer1AlbedoTex, "White", false, -460f, l1UvNode, l1UvSlot, out _, out l1AlbedoNode);
                    AddTextureSampler("Layer 1 Normal Map", "_Layer1_BumpMap", layer1NormalTex, "NormalMap", true, -100f, l1UvNode, l1UvSlot, out _, out l1NormalNode);
                    AddTextureSampler("Layer 1 Metallic Smoothness", "_Layer1_MetallicGlossMap", layer1MsTex, "Black", false, 460f, l1UvNode, l1UvSlot, out _, out l1MsNode);
                    if (depthMaskOut != null && l1AlbedoNode != null && _tMultiplyNode != null)
                    {
                        object l1AlphaMask = ResolveChannelNode(l1AlbedoNode, useTriplanar, 7, 4, -420f, out int l1AlphaMaskSlot);
                        object effMaskNode = l1AlphaMask;
                        int effMaskSlot = l1AlphaMaskSlot;
                        if (_tAddNode != null && _tSaturateNode != null)
                        {
                            // Solidify the 0-depth contact collar (depthMask^2) while keeping outer intersection organic
                            object dmSq = AddNewNode(_tMultiplyNode, 40f, -540f);
                            Connect(graph, connectMi, depthMaskOut, depthMaskOutSlot, dmSq, 0);
                            Connect(graph, connectMi, depthMaskOut, depthMaskOutSlot, dmSq, 1);

                            object addRim = AddNewNode(_tAddNode, 110f, -490f);
                            Connect(graph, connectMi, l1AlphaMask, l1AlphaMaskSlot, addRim, 0);
                            Connect(graph, connectMi, dmSq, 2, addRim, 1);

                            object satRim = AddNewNode(_tSaturateNode, 180f, -490f);
                            Connect(graph, connectMi, addRim, 2, satRim, 0);
                            effMaskNode = satRim;
                            effMaskSlot = 1;
                        }
                        object effMul = AddNewNode(_tMultiplyNode, 250f, -520f);
                        Connect(graph, connectMi, finalMaskNode, finalMaskSlot, effMul, 0);
                        Connect(graph, connectMi, effMaskNode, effMaskSlot, effMul, 1);
                        finalMaskNode = effMul;
                        finalMaskSlot = 2;
                    }
                }

                // Connect BaseColor (layered blend, single-layer depth tint fallback, or base texture)
                if (l1AlbedoNode != null)
                {
                    WireBlendOrSingle(albedoNode, 0, l1AlbedoNode, 0, finalMaskNode, finalMaskSlot, FindBlock("BaseColor"), 0, -40f, -320f);
                }
                else if (depthMaskOut != null && albedoNode != null && _tLerpNode != null && _tColorProp != null)
                {
                    object foamColorProp = AddColorProp("Intersection Color", "_IntersectionColor", Color.white);
                    object foamColorNode = AddPropertyNode(foamColorProp, -260f, -420f);
                    WireBlendOrSingle(albedoNode, 0, foamColorNode, 0, finalMaskNode, finalMaskSlot, FindBlock("BaseColor"), 0, -40f, -320f);
                }
                else if (albedoNode != null)
                {
                    Connect(graph, connectMi, albedoNode, 0, FindBlock("BaseColor"), 0);
                }

                // Connect NormalTS
                WireBlendOrSingle(l0NormalOut, l0NormalOutSlot, l1NormalNode, 0, finalMaskNode, finalMaskSlot, FindBlock("NormalTS"), 0, -20f, 80f);

                // Connect Metallic & Smoothness (layered PBR blend when L1 exists, scalar fallback when msNode missing)
                if ((msNode != null || l1MsNode != null) && (!useTriplanar || _tSplitNode != null))
                {
                    object l0Met = ResolveChannelNode(msNode, useTriplanar, 4, 1, 320f, out int l0MetSlot);
                    object l0Sm  = ResolveChannelNode(msNode, useTriplanar, 7, 4, 360f, out int l0SmSlot);
                    object l1Met = ResolveChannelNode(l1MsNode, useTriplanar, 4, 1, 460f, out int l1MetSlot);
                    object l1Sm  = ResolveChannelNode(l1MsNode, useTriplanar, 7, 4, 500f, out int l1SmSlot);
                    WireBlendOrSingle(l0Met, l0MetSlot, l1Met, l1MetSlot, l1AlbedoNode != null ? finalMaskNode : null, finalMaskSlot, FindBlock("Metallic"), 0, -20f, 320f);
                    WireBlendOrSingle(l0Sm, l0SmSlot, l1Sm, l1SmSlot, l1AlbedoNode != null ? finalMaskNode : null, finalMaskSlot, FindBlock("Smoothness"), 0, -20f, 420f);
                }
                else if (_tVec1Prop != null)
                {
                    var d0 = detail ?? (manifest?.material_details != null && manifest.material_details.Length > 0 ? manifest.material_details[0] : null);
                    float metVal = d0 != null ? d0.metallic : 0f;
                    float smVal  = d0 != null ? d0.smoothness : 0.5f;
                    object metProp = AddFloatProp("Metallic", "_Metallic", metVal);
                    Connect(graph, connectMi, AddPropertyNode(metProp, -200f, 260f), 0, FindBlock("Metallic"), 0);

                    object smProp = AddFloatProp("Smoothness", "_Smoothness", smVal);
                    Connect(graph, connectMi, AddPropertyNode(smProp, -200f, 380f), 0, FindBlock("Smoothness"), 0);
                }

                if (occNode != null && (!useTriplanar || _tSplitNode != null))
                    ConnectChannel(occNode, useTriplanar, 5, 2, FindBlock("Occlusion"), 0, 640f); // G

                if (emiNode != null)
                    Connect(graph, connectMi, emiNode, 0, FindBlock("Emission"), 0);

                if (alphaMode == "cutout" || alphaMode == "transparent")
                {
                    if (albedoNode != null && (!useTriplanar || _tSplitNode != null))
                    {
                        object l0Alpha = ResolveChannelNode(albedoNode, useTriplanar, 7, 4, -180f, out int l0AlphaSlot);
                        if (depthMaskOut != null && finalMaskNode != null && _tMaximumNode != null)
                        {
                            object maxAlpha = AddNewNode(_tMaximumNode, 180f, -200f);
                            Connect(graph, connectMi, l0Alpha, l0AlphaSlot, maxAlpha, 0);
                            Connect(graph, connectMi, finalMaskNode, finalMaskSlot, maxAlpha, 1);
                            Connect(graph, connectMi, maxAlpha, 2, FindBlock("Alpha"), 0);
                        }
                        else if (l1AlbedoNode != null && finalMaskNode != null && _tLerpNode != null)
                        {
                            object l1Alpha = ResolveChannelNode(l1AlbedoNode, useTriplanar, 7, 4, -420f, out int l1AlphaSlot);
                            WireBlendOrSingle(l0Alpha, l0AlphaSlot, l1Alpha, l1AlphaSlot, finalMaskNode, finalMaskSlot, FindBlock("Alpha"), 0, 120f, -200f);
                        }
                        else
                        {
                            Connect(graph, connectMi, l0Alpha, l0AlphaSlot, FindBlock("Alpha"), 0);
                        }
                    }
                    else if (finalMaskNode != null)
                    {
                        Connect(graph, connectMi, finalMaskNode, finalMaskSlot, FindBlock("Alpha"), 0);
                    }
                }

                // 5. Serialize .shadergraph to Assets folder and import
                string sgAssetPath = $"{texFolderRel}/{safeMat}.shadergraph".Replace('\\', '/');
                string diskPath = Path.GetFullPath(sgAssetPath);
                var writeMi = _tFileUtilities.GetMethod("WriteShaderGraphToDisk", BindingFlags.Static | BindingFlags.Public | BindingFlags.NonPublic);
                if (writeMi == null)
                    return null;

                object written = writeMi.Invoke(null, new object[] { diskPath, graph });
                if (written == null)
                {
                    Debug.LogWarning($"[1Click] FileUtilities.WriteShaderGraphToDisk returned null for '{sgAssetPath}'.");
                    return null;
                }

                AssetDatabase.ImportAsset(sgAssetPath, ImportAssetOptions.ForceSynchronousImport | ImportAssetOptions.ForceUpdate);
                Shader sgShader = AssetDatabase.LoadAssetAtPath<Shader>(sgAssetPath);
                if (sgShader != null)
                    Debug.Log($"[1Click] Generated Shader Graph via Reflection: {sgAssetPath}");
                return sgShader;
            }
            catch (Exception ex)
            {
                Debug.LogWarning($"[1Click] ShaderGraph Reflection build failed for '{safeMat}': {ex.GetBaseException().Message}");
                return null;
            }
        }
    }
}
#endif
