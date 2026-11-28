"""
Cycles studio render of a KiCad GLB export.
Usage: blender -b -P render_pcb.py -- <board.glb> <out.png> <front|back> <resx> <resy> <samples> [save.blend]
"""
import bpy, sys, math
from mathutils import Vector, Euler

argv = sys.argv[sys.argv.index('--') + 1:]
GLB, OUT, SIDE = argv[0], argv[1], argv[2]
RX, RY, SAMPLES = int(argv[3]), int(argv[4]), int(argv[5])
SAVE = argv[6] if len(argv) > 6 else None
HDRI = r"C:\Program Files\Blender Foundation\Blender 4.5\4.5\datafiles\studiolights\world\studio.exr"

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=GLB)
scene = bpy.context.scene
vl = bpy.context.view_layer
vl.update()

# ---------------------------------------------------------------- helpers
def new_mat(name):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new('ShaderNodeOutputMaterial')
    return m, nt, out

def principled(name, color, metallic=0.0, rough=0.5, coat=0.0, coat_rough=0.05,
               transmission=0.0, ior=1.5, spec=0.5, alpha=1.0):
    m, nt, out = new_mat(name)
    b = nt.nodes.new('ShaderNodeBsdfPrincipled')
    b.inputs['Base Color'].default_value = (*color, 1)
    b.inputs['Metallic'].default_value = metallic
    b.inputs['Roughness'].default_value = rough
    b.inputs['Coat Weight'].default_value = coat
    b.inputs['Coat Roughness'].default_value = coat_rough
    b.inputs['Transmission Weight'].default_value = transmission
    b.inputs['IOR'].default_value = ior
    b.inputs['Specular IOR Level'].default_value = spec
    b.inputs['Alpha'].default_value = alpha
    nt.links.new(b.outputs[0], out.inputs[0])
    return m

def soldermask(name, color, tint, opacity=0.62, gloss_rough=0.10):
    """Translucent glossy soldermask: copper/FR4 beneath shows through, as on real boards."""
    m, nt, out = new_mat(name)
    n = nt.nodes
    base = n.new('ShaderNodeBsdfPrincipled')
    base.inputs['Base Color'].default_value = (*color, 1)
    base.inputs['Roughness'].default_value = 0.45
    base.inputs['Specular IOR Level'].default_value = 0.0
    tr = n.new('ShaderNodeBsdfTransparent')
    tr.inputs['Color'].default_value = (*tint, 1)
    mix = n.new('ShaderNodeMixShader'); mix.inputs[0].default_value = opacity
    nt.links.new(tr.outputs[0], mix.inputs[1]); nt.links.new(base.outputs[0], mix.inputs[2])
    gl = n.new('ShaderNodeBsdfGlossy'); gl.inputs['Roughness'].default_value = gloss_rough
    fr = n.new('ShaderNodeFresnel'); fr.inputs['IOR'].default_value = 1.52
    mix2 = n.new('ShaderNodeMixShader')
    nt.links.new(fr.outputs[0], mix2.inputs[0])
    nt.links.new(mix.outputs[0], mix2.inputs[1]); nt.links.new(gl.outputs[0], mix2.inputs[2])
    nt.links.new(mix2.outputs[0], out.inputs[0])
    return m

# ---------------------------------------------------------------- board materials
M = {
    'fr4':    principled('FR4', (0.085, 0.075, 0.03), rough=0.55),
    'copper': principled('Copper', (0.93, 0.60, 0.47), metallic=1, rough=0.32),
    'enig':   principled('ENIG gold', (1.0, 0.64, 0.20), metallic=1, rough=0.14),
    'mask':   soldermask('Soldermask', (0.003, 0.07, 0.018), (0.22, 0.80, 0.30), opacity=0.32),
    'silk':   principled('Silkscreen', (0.86, 0.86, 0.83), rough=0.6, spec=0.3),
}
# KiCad GLB layer meshes are identified by their (unique) KiCad colours
layer_by_color = [
    ((0.70, 0.61, 0.00), 'copper'),  # tracks / zones (KiCad copper colour)
    ((0.50, 0.50, 0.50), 'enig'),    # pads (exposed copper)
    ((1.00, 1.00, 1.00), 'silk'),
    ((0.08, 0.20, 0.14), 'mask'),
    ((0.42, 0.45, 0.29), 'fr4'),
]

# component materials (KiCad exports everything with metallic=1, roughness=1)
PICO_MASK = soldermask('Pico soldermask', (0.008, 0.16, 0.035), (0, 0, 0), opacity=1.0, gloss_rough=0.12)

def comp_fix(mat):
    b = mat.node_tree.nodes.get('Principled BSDF')
    if not b:
        return
    c = b.inputs['Base Color'].default_value
    r, g, bl = c[0], c[1], c[2]
    mx, mn = max(r, g, bl), min(r, g, bl)
    sat = 0 if mx == 0 else (mx - mn) / mx
    if mx > 0.55 and sat < 0.3:                # tinned leads, shields, end caps
        b.inputs['Metallic'].default_value = 1.0
        b.inputs['Roughness'].default_value = 0.28
    elif mx < 0.05:                            # black epoxy packages
        b.inputs['Metallic'].default_value = 0.0
        b.inputs['Roughness'].default_value = 0.42
        b.inputs['Base Color'].default_value = (0.012, 0.012, 0.013, 1)
    elif g > 0.15 and r < 0.05 and bl < 0.1:   # Pico module PCB soldermask
        return 'PICO'
    else:                                      # ceramics, plastics
        b.inputs['Metallic'].default_value = 0.0
        b.inputs['Roughness'].default_value = 0.4

def close(a, b, tol=0.012):
    return all(abs(x - y) < tol for x, y in zip(a, b))

board_meshes = []
for o in [o for o in scene.objects if o.type == 'MESH']:
    mats = [s.material for s in o.material_slots]
    handled = False
    is_board_layer = o.parent is not None and o.parent.name == 'Node_0'
    if is_board_layer and len(mats) == 1 and mats[0] and mats[0].node_tree.nodes.get('Principled BSDF'):
        col = tuple(mats[0].node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value[:3])
        for ref, key in layer_by_color:
            if close(col, ref):
                o.material_slots[0].material = M[key]
                board_meshes.append(o); handled = True
                break
    if not handled:
        for s in o.material_slots:
            m = s.material
            if m and not m.get('_fixed'):
                if comp_fix(m) == 'PICO':
                    s.material = PICO_MASK
                    continue
                m['_fixed'] = True

# LEDs: KiCad model is red for both; D1 is green. Clear tinted epoxy.
def led_mat(name, col):
    return principled(name, col, rough=0.04, transmission=1.0, ior=1.54, spec=0.5)
red_led, green_led = led_mat('LED red', (1.0, 0.06, 0.03)), led_mat('LED green', (0.15, 1.0, 0.25))
for o in scene.objects:
    if o.type == 'MESH' and o.parent and o.parent.name in ('D1', 'D2'):
        o.data = o.data.copy()
        for s in o.material_slots:
            b = s.material.node_tree.nodes.get('Principled BSDF') if s.material else None
            if b and b.inputs['Base Color'].default_value[0] > 0.3 and b.inputs['Base Color'].default_value[1] < 0.05:
                s.material = green_led if o.parent.name == 'D1' else red_led

print('BOARD LAYERS:', [(o.name, o.material_slots[0].material.name) for o in board_meshes])

# smooth shading on component models (KiCad tessellation is coarse)
for o in scene.objects:
    if o.type == 'MESH' and o not in board_meshes:
        for p in o.data.polygons:
            p.use_smooth = True
        try:
            o.data.set_sharp_from_angle(angle=math.radians(35))
        except Exception:
            pass

# ---------------------------------------------------------------- pose the board
root = bpy.data.objects['Node_0']
vl.update()
pts = [o.matrix_world @ Vector(c) for o in scene.objects if o.type == 'MESH' for c in o.bound_box]
ctr = Vector([(min(p[i] for p in pts) + max(p[i] for p in pts)) / 2 for i in range(3)])
ctr.z = 0.000775  # mid-thickness of the board
pivot = bpy.data.objects.new('BoardPivot', None)
scene.collection.objects.link(pivot)
root.parent = pivot
root.location = root.location - ctr
flip = math.pi if SIDE == 'back' else 0.0
# lay the board flat, flipped around its long axis for the back view, slight yaw for a 3/4 look
pivot.rotation_euler = Euler((0, flip, math.radians(-24 if SIDE == 'front' else 24)), 'XYZ')
pivot.location = (0, 0, 0.022)
vl.update()

# ---------------------------------------------------------------- studio
# seamless backdrop: floor plane curving up into a wall behind
bpy.ops.mesh.primitive_plane_add(size=1)
floor = bpy.context.active_object
floor.name = 'Backdrop'
me = floor.data
import bmesh
bm = bmesh.new()
W, R, D = 1.6, 0.35, 0.9
segs = 24
verts_rows = []
prof = [(-D, 0.0)]
for i in range(segs + 1):
    a = -math.pi / 2 + (math.pi / 2) * i / segs
    prof.append((0.35 + R * math.cos(a), R + R * math.sin(a)))
prof.append((0.35 + R, 1.2))
for (yv, zv) in prof:
    verts_rows.append((bm.verts.new((-W / 2, yv, zv)), bm.verts.new((W / 2, yv, zv))))
for (a0, a1), (b0, b1) in zip(verts_rows, verts_rows[1:]):
    bm.faces.new((a0, a1, b1, b0))
bm.to_mesh(me); bm.free()
for p in me.polygons: p.use_smooth = True
floor.rotation_euler.z = math.radians(180)  # wall behind the board as seen from camera at -Y... (camera on +Y side after this)
floor.location = (0, 0, 0)
bd = principled('Backdrop', (0.055, 0.058, 0.062), rough=0.55, spec=0.35)
floor.data.materials.append(bd)

def area(name, loc, size, power, color=(1, 1, 1), shape='RECTANGLE', size_y=None, target=(0, 0, 0.02), spread=180):
    L = bpy.data.lights.new(name, 'AREA')
    L.shape = shape; L.size = size; L.size_y = size_y or size
    L.energy = power; L.color = color
    L.spread = math.radians(spread)
    o = bpy.data.objects.new(name, L)
    scene.collection.objects.link(o)
    o.location = loc
    d = Vector(target) - Vector(loc)
    o.rotation_euler = d.to_track_quat('-Z', 'Y').to_euler()
    return o

# camera looks from -Y towards +Y (backdrop wall at +Y)
floor.rotation_euler.z = 0
area('Key',  (-0.30, -0.28, 0.42), 0.32, 4.0, (1.0, 0.97, 0.93), size_y=0.22)
area('Fill', ( 0.38, -0.18, 0.20), 0.30, 0.9,  (0.92, 0.96, 1.0))
area('Rim',  ( 0.05,  0.32, 0.22), 0.55, 2.5, (1.0, 1.0, 1.0), size_y=0.06)
area('Reflector', (0.0, 0.31, 0.37), 0.55, 0.3, (1.0, 1.0, 1.0), size_y=0.22)
area('Top',  ( 0.00,  0.00, 0.60), 0.50, 0.8, (1.0, 1.0, 1.0))

# world: studio HDRI for reflections only, dark for camera rays
world = bpy.data.worlds.new('World'); scene.world = world
world.use_nodes = True
wn = world.node_tree; wn.nodes.clear()
wo = wn.nodes.new('ShaderNodeOutputWorld')
env = wn.nodes.new('ShaderNodeTexEnvironment')
try:
    env.image = bpy.data.images.load(HDRI)
except Exception as e:
    print('HDRI load failed', e)
bg = wn.nodes.new('ShaderNodeBackground'); bg.inputs['Strength'].default_value = 0.06
wn.links.new(env.outputs[0], bg.inputs[0])
bg2 = wn.nodes.new('ShaderNodeBackground'); bg2.inputs['Color'].default_value = (0.01, 0.01, 0.012, 1)
lp = wn.nodes.new('ShaderNodeLightPath')
mx = wn.nodes.new('ShaderNodeMixShader')
wn.links.new(lp.outputs['Is Camera Ray'], mx.inputs[0])
wn.links.new(bg.outputs[0], mx.inputs[1]); wn.links.new(bg2.outputs[0], mx.inputs[2])
wn.links.new(mx.outputs[0], wo.inputs[0])

# ---------------------------------------------------------------- camera
cam_d = bpy.data.cameras.new('Cam'); cam_d.lens = 90; cam_d.sensor_fit = 'AUTO'
cam = bpy.data.objects.new('Cam', cam_d); scene.collection.objects.link(cam)
scene.camera = cam
scene.render.resolution_x, scene.render.resolution_y = RX, RY
scene.render.resolution_percentage = 100
el = math.radians(48)
dirv = Vector((0, -math.cos(el), math.sin(el)))
target = Vector((0, 0.004, pivot.location.z))
cam.rotation_euler = (-dirv).to_track_quat('-Z', 'Y').to_euler()
cam.location = target + dirv * 0.5
vl.update()
# fit framing to the board
dg = bpy.context.evaluated_depsgraph_get()
coords = []
for o in board_meshes:
    for c in o.bound_box:
        coords.extend(o.matrix_world @ Vector(c))
loc, scale = cam.camera_fit_coords(dg, coords)
off = Vector(loc) - target
cam.location = target + off * 1.10
cam_d.dof.use_dof = True
cam_d.dof.focus_distance = (cam.location - target).length
cam_d.dof.aperture_fstop = 22
cam_d.clip_start = 0.01

# ---------------------------------------------------------------- render settings
scene.render.engine = 'CYCLES'
prefs = bpy.context.preferences.addons['cycles'].preferences
prefs.compute_device_type = 'OPTIX'
prefs.get_devices()
for d in prefs.devices:
    d.use = (d.type == 'OPTIX')
print('DEVICES:', [(d.name, d.type, d.use) for d in prefs.devices])
cy = scene.cycles
cy.device = 'GPU'
cy.samples = SAMPLES
cy.use_adaptive_sampling = True
cy.adaptive_threshold = 0.0015
cy.adaptive_min_samples = 512
cy.use_denoising = True
cy.denoiser = 'OPENIMAGEDENOISE'
cy.denoising_input_passes = 'RGB_ALBEDO_NORMAL'
cy.denoising_prefilter = 'ACCURATE'
cy.denoising_quality = 'HIGH'
cy.denoising_use_gpu = True
cy.max_bounces = 24
cy.diffuse_bounces = 6
cy.glossy_bounces = 10
cy.transmission_bounces = 16
cy.transparent_max_bounces = 32
cy.caustics_reflective = False
cy.caustics_refractive = False
cy.blur_glossy = 0.5
scene.render.film_transparent = False
scene.view_settings.view_transform = 'AgX'
scene.view_settings.look = 'AgX - Medium High Contrast'
scene.view_settings.exposure = 0.0
scene.render.image_settings.file_format = 'PNG'
scene.render.image_settings.color_depth = '16'
scene.render.filepath = OUT

if SAVE:
    bpy.ops.wm.save_as_mainfile(filepath=SAVE, compress=True)
bpy.ops.render.render(write_still=True)
print('WROTE', OUT)
