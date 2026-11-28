"""
Exploded Cycles render of the M2009 cartridge in its 3D-printed (FDM) enclosure.

Usage:
  blender -b -P render_exploded.py -- <board.glb> <case_dir> <out.png> <resx> <resy> <samples> [explode] [save.blend|-] [az=DEG] [el=DEG] [leds=flush|bent|kicad] [pose=flat|stand] [turntable=N] [turns=1] [close=0|1] [fps=30] [step=1]

  board.glb  KiCad GLB export (see render_pcb.py; export with --no-dnp)
  case_dir   enclosure STLs in *print* layout (outer faces on Z = 0), named p2000t-m2009-<part>.stl
  explode    0 = assembled, 1 = the explode offsets from cartridge.json (default 1)
  az, el     camera azimuth (from +Y towards +X) and elevation in degrees (default 34 / 27)
  leds       flush (default): D1/D2 seated on the board, as the case is designed
             bent: leads bent 90°, domes out of the label-end wall (case.scad led_mount="bent";
                   pass the STLs exported with it as case_dir)
             kicad: KiCad's model as exported (3 mm stand-off)
  pose       flat (default, top shell up) | stand (connector end down, as in the slot)
  turntable  N frames per full turn; turns (default 1); close=1 closes the cartridge during
             the last turn (it starts exploded by the explode factor).
             out.png is then a frame prefix, e.g. ...\\frames\\f_;
             fps (default 30), step (render every step-th frame, for a quick check)

Frames: the case frame of case.scad (mm; X width, Y length, +Y = label end, Z = thickness,
Z 0 = outer face of the top shell) is turned upside down into the world (metres) so the top
shell is on top. The board is placed with pcb.scad's pcb_matrix(). The FDM surface finish is
computed from each part's own print-frame coordinates: textured-PEI grain on faces that sat
on the build plate, 0.2 mm layer lines on walls, diagonal top-layer lines on up-facing faces.
"""
import bpy, bmesh, sys, os, math
from mathutils import Vector, Matrix, Euler

argv = sys.argv[sys.argv.index('--') + 1:]
OPTS = dict(a.split('=', 1) for a in argv if '=' in a)
argv = [a for a in argv if '=' not in a]
GLB, CASE, OUT = argv[0], argv[1], argv[2]
RX, RY, SAMPLES = int(argv[3]), int(argv[4]), int(argv[5])
EXPLODE = float(argv[6]) if len(argv) > 6 else 1.0
LEDS = OPTS.get('leds', 'flush')      # flush | bent | kicad
POSE = OPTS.get('pose', 'flat')       # flat | stand
TT = int(OPTS.get('turntable', 0))    # > 0: turntable animation, this many frames per turn
TURNS = int(OPTS.get('turns', 1))     # number of turns
CLOSE = OPTS.get('close', '0') == '1' # 1: the parts come together during the last turn
SAVE = argv[7] if len(argv) > 7 and argv[7] != '-' else None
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

# ================================================================ FDM plastic
def fdm_material(name, color, layer_h=0.2, line_w=0.45, bump_m=6e-5):
    """PLA with print texture, from object (print-frame) coordinates in metres."""
    m, nt, out = new_mat(name)
    N = nt.nodes
    L = nt.links.new

    def node(kind, **kw):
        n = N.new(kind)
        for k, v in kw.items():
            setattr(n, k, v)
        return n

    def op(operation, a, b=None, c=None):
        n = node('ShaderNodeMath', operation=operation)
        for i, v in enumerate((a, b, c)):
            if v is None:
                continue
            if isinstance(v, (int, float)):
                n.inputs[i].default_value = v
            else:
                L(v, n.inputs[i])
        return n.outputs[0]

    tc = node('ShaderNodeTexCoord')
    mm = node('ShaderNodeVectorMath', operation='SCALE')
    mm.inputs['Scale'].default_value = 1000.0            # metres -> mm
    L(tc.outputs['Object'], mm.inputs[0])
    pos = node('ShaderNodeSeparateXYZ'); L(mm.outputs[0], pos.inputs[0])
    nrm = node('ShaderNodeSeparateXYZ'); L(tc.outputs['Normal'], nrm.inputs[0])

    # --- textured PEI build plate: fine granular grain (~0.3 mm)
    n1 = node('ShaderNodeTexNoise'); L(mm.outputs[0], n1.inputs['Vector'])
    n1.inputs['Scale'].default_value = 2.2
    n1.inputs['Detail'].default_value = 8.0
    n1.inputs['Roughness'].default_value = 0.7
    vo = node('ShaderNodeTexVoronoi'); L(mm.outputs[0], vo.inputs['Vector'])
    vo.inputs['Scale'].default_value = 3.0
    h_plate = op('ADD', op('MULTIPLY', n1.outputs['Fac'], 0.65),
                 op('MULTIPLY', op('SUBTRACT', 1.0, vo.outputs['Distance']), 0.45))

    # --- layer lines on walls: rounded beads, sharp valleys, slight per-layer wobble
    wob = node('ShaderNodeTexNoise'); L(mm.outputs[0], wob.inputs['Vector'])
    wob.inputs['Scale'].default_value = 0.35
    zz = op('ADD', pos.outputs['Z'], op('MULTIPLY', wob.outputs['Fac'], 0.03))
    h_layer = op('ABSOLUTE', op('SINE', op('MULTIPLY', zz, math.pi / layer_h)))
    h_layer = op('POWER', h_layer, 0.6)

    # --- top skin: diagonal extrusion lines
    u = op('MULTIPLY', op('ADD', pos.outputs['X'], pos.outputs['Y']), 0.7071)
    h_top = op('ABSOLUTE', op('SINE', op('MULTIPLY', u, math.pi / line_w)))

    # --- which finish applies: by print-frame normal
    nz = nrm.outputs['Z']
    plate = node('ShaderNodeMapRange'); L(nz, plate.inputs['Value'])
    plate.inputs['From Min'].default_value = -0.97; plate.inputs['From Max'].default_value = -0.80
    plate.inputs['To Min'].default_value = 1.0;     plate.inputs['To Max'].default_value = 0.0
    top = node('ShaderNodeMapRange'); L(nz, top.inputs['Value'])
    top.inputs['From Min'].default_value = 0.80;    top.inputs['From Max'].default_value = 0.97
    wall = op('MAXIMUM', op('SUBTRACT', op('SUBTRACT', 1.0, plate.outputs[0]), top.outputs[0]), 0.0)

    height = op('ADD', op('ADD',
                op('MULTIPLY', plate.outputs[0], op('MULTIPLY', h_plate, 2.2)),
                op('MULTIPLY', wall, op('MULTIPLY', h_layer, 0.55))),
                op('MULTIPLY', top.outputs[0], op('MULTIPLY', h_top, 0.3)))
    bump = node('ShaderNodeBump'); L(height, bump.inputs['Height'])
    bump.inputs['Distance'].default_value = bump_m
    bump.inputs['Strength'].default_value = 1.0

    rough = op('ADD', op('ADD',
               op('MULTIPLY', plate.outputs[0], 0.62),
               op('MULTIPLY', wall, 0.40)),
               op('MULTIPLY', top.outputs[0], 0.33))

    b = node('ShaderNodeBsdfPrincipled')
    b.inputs['Base Color'].default_value = (*color, 1)
    b.inputs['Specular IOR Level'].default_value = 0.5
    L(rough, b.inputs['Roughness'])
    L(bump.outputs['Normal'], b.inputs['Normal'])
    L(b.outputs[0], out.inputs[0])
    return m

PLA = {   # cartridge.json colours (sRGB) in linear
    'black':  fdm_material('PLA black',  (0.019, 0.019, 0.022)),
    'orange': fdm_material('PLA orange', (1.0, 0.171, 0.0)),
    'white':  fdm_material('PLA white',  (0.91, 0.91, 0.91)),
}

# ================================================================ assembly
def parent_to(o, p):
    o.parent = p
    o.matrix_parent_inverse = Matrix.Identity(4)

MM = 0.001
asm = bpy.data.objects.new('Assembly', None)
scene.collection.objects.link(asm)
if POSE == 'stand':   # as in the P2000T slot: connector end down, label end up, cover facing +Y
    asm.rotation_euler = (math.pi / 2, 0, 0)
else:                 # lying, case frame upside down: top shell up
    asm.rotation_euler = (math.pi, 0, 0)

# board: Blender GLB import (metres) -> case frame, pcb.scad pcb_matrix()
holder = bpy.data.objects.new('PCB', None)
scene.collection.objects.link(holder)
parent_to(holder, asm)
holder.location = (61.59 * MM, 63.78 * MM, 9.0 * MM)
holder.rotation_euler = (0, math.pi, 0)
parent_to(bpy.data.objects['Node_0'], holder)

# ================================================================ LEDs D1, D2
# KiCad's LED_D5.0mm model stands 3 mm off the board (dome 4.2 proud of the top face). The
# case is designed for them seated (flange on the board, dome 1.2 proud), or for bent leads
# (case.scad led_mount = "bent"). Case frame, mm: board F side at Z 7.4, B side at Z 9.0.
LED_POS = [('D1', -29.45, green_led), ('D2', -36.44, red_led)]
LED_Y, PCB_F, PCB_B = 42.585, 7.4, 9.0
vl.update()
case_inv = asm.matrix_world.inverted()

def to_case(o):            # object local -> case frame (mm)
    return Matrix.Scale(1000, 4) @ case_inv @ o.matrix_world

def trim_below(o, z_cut):  # remove geometry beyond case Z = z_cut (lead ends under the board)
    M = to_case(o); Mi = M.inverted()
    co = Mi @ Vector((0, 0, z_cut)); no = (M.to_3x3().transposed() @ Vector((0, 0, 1))).normalized()
    bm = bmesh.new(); bm.from_mesh(o.data)
    bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], plane_co=co, plane_no=no,
                           clear_outer=True)
    bm.to_mesh(o.data); bm.free()

led_meshes = {r: [o for o in scene.objects if o.type == 'MESH' and o.parent and o.parent.name == r]
              for r, _, _ in LED_POS}
if LEDS == 'flush':
    for ref, _, _ in LED_POS:
        e = bpy.data.objects[ref]
        zs = []
        for o in led_meshes[ref]:
            M = to_case(o)
            vs = [M @ v.co for v in o.data.vertices]
            cx = sum(v.x for v in vs) / len(vs); cy = sum(v.y for v in vs) / len(vs)
            rmax = max(math.hypot(v.x - cx, v.y - cy) for v in vs)
            zs += [v.z for v in vs if math.hypot(v.x - cx, v.y - cy) > rmax - 0.05]   # flange rim
        dz = PCB_F - max(zs)                                   # flange base onto the board
        e.matrix_world.translation += asm.matrix_world.to_3x3() @ Vector((0, 0, dz * MM))
        vl.update()
        for o in led_meshes[ref]:
            trim_below(o, PCB_B + 1.0)                         # trimmed leads, 1 mm past the B side
        print(f'LED {ref}: seated, moved {dz:.3f} mm')
elif LEDS == 'bent':
    # same numbers as case.scad (led_axis_z, led_flange_y, led_flange_d, led_len): inserted from
    # the B side, leads bent 1 mm below it, the LEDs mid-thickness just past the board edge
    AX_Z, FL_Y, FL_D, L_LEN, BODY_D, BEND_R = 10.0, 46.3, 5.8, 8.6, 5.0, 0.6
    for ref, _, _ in LED_POS:
        for o in led_meshes[ref]:
            bpy.data.objects.remove(o, do_unlink=True)
    leds_root = bpy.data.objects.new('LEDs bent', None); scene.collection.objects.link(leds_root)
    parent_to(leds_root, asm)
    leads_mat = principled('Tinned lead', (0.80, 0.80, 0.78), metallic=1, rough=0.22)
    frame_mat = principled('Lead frame', (0.85, 0.85, 0.83), metallic=1, rough=0.12)
    solder_mat = principled('Solder', (0.82, 0.82, 0.80), metallic=1, rough=0.18)

    def lathe(name, prof, x, mat, seg=96, axis='y', yc=0.0):
        # prof: [(r, t)] in mm, revolved around the line X = x, Z = AX_Z along +Y (axis 'y'),
        # or around X = x, Y = yc along +Z (axis 'z')
        def pt(r, t, k):
            c, sn = r * math.cos(2 * math.pi * k / seg), r * math.sin(2 * math.pi * k / seg)
            return ((x + c) * MM, t * MM, (AX_Z + sn) * MM) if axis == 'y' else \
                   ((x + c) * MM, (yc + sn) * MM, t * MM)
        bm = bmesh.new(); rings = []
        for r, t in prof:
            if r < 1e-6:
                rings.append([bm.verts.new(pt(0, t, 0))])
            else:
                rings.append([bm.verts.new(pt(r, t, k)) for k in range(seg)])
        for a, b in zip(rings, rings[1:]):
            if len(a) == 1:
                for k in range(seg): bm.faces.new((a[0], b[(k + 1) % seg], b[k]))
            elif len(b) == 1:
                for k in range(seg): bm.faces.new((a[k], a[(k + 1) % seg], b[0]))
            else:
                for k in range(seg): bm.faces.new((a[k], a[(k + 1) % seg], b[(k + 1) % seg], b[k]))
        me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
        for p in me.polygons: p.use_smooth = True
        me.set_sharp_from_angle(angle=math.radians(40))
        me.materials.append(mat)
        o = bpy.data.objects.new(name, me); scene.collection.objects.link(o); parent_to(o, leds_root)
        return o

    def wire(name, pts, x, mat, r=0.25):
        cu = bpy.data.curves.new(name, 'CURVE'); cu.dimensions = '3D'
        cu.bevel_depth = r * MM; cu.bevel_resolution = 4; cu.use_fill_caps = True
        sp = cu.splines.new('POLY'); sp.points.add(len(pts) - 1)
        for p, (y, z) in zip(sp.points, pts):
            p.co = (x * MM, y * MM, z * MM, 1)
        cu.materials.append(mat)
        o = bpy.data.objects.new(name, cu); scene.collection.objects.link(o); parent_to(o, leds_root)
        return o

    for ref, xc, mat in LED_POS:
        dome_y0 = FL_Y + L_LEN - BODY_D / 2
        prof = [(0, FL_Y), (FL_D / 2 - 0.15, FL_Y), (FL_D / 2, FL_Y + 0.15), (FL_D / 2, FL_Y + 0.85),
                (FL_D / 2 - 0.15, FL_Y + 1.0), (BODY_D / 2, FL_Y + 1.0)]
        prof += [(BODY_D / 2 * math.cos(a), dome_y0 + BODY_D / 2 * math.sin(a))
                 for a in [math.pi / 2 * i / 24 for i in range(25)]]
        prof[-1] = (0, dome_y0 + BODY_D / 2)
        lathe(f'{ref} epoxy', prof, xc, mat)
        # leads: soldered on the F side (trimmed 1 mm past it), through the board, down to the
        # axis below the B side, 90° bend, into the flange
        for k, s in enumerate((-1.27, 1.27)):
            arc = [(LED_Y + BEND_R - BEND_R * math.cos(a), AX_Z - BEND_R + BEND_R * math.sin(a))
                   for a in [math.pi / 2 * i / 10 for i in range(11)]]
            wire(f'{ref} lead {k}', [(LED_Y, PCB_F - 1.0)] + arc + [(FL_Y + 0.6, AX_Z)], xc + s, leads_mat)
            # solder fillet on the F side
            lathe(f'{ref} solder {k}', [(0, PCB_F - 0.75), (0.45, PCB_F - 0.45), (0.85, PCB_F - 0.02), (0, PCB_F - 0.02)],
                  xc + s, solder_mat, axis='z', yc=LED_Y)
            # lead frame inside the epoxy: post (anode) and anvil with the die cup (cathode)
            length = 3.2 if k else 3.6
            wire(f'{ref} frame {k}', [(FL_Y + 0.5, AX_Z), (FL_Y + 0.5 + length, AX_Z)], xc + s * 0.7,
                 frame_mat, r=0.3 if k else 0.45)
    print('LEDs: bent leads, mid-thickness through the label-end wall')

# explode offsets (case frame, mm) from cartridge.json
GROUP = {'top': (0, 0, -64), 'pcb': (0, 0, 0), 'bottom': (0, 0, 70)}   # cartridge.json top: -42; opened up so the board shows
PARTS = [  # part, group, colour, own explode
    ('top_main',            'top',    'black',  (0, 0, 0)),
    ('top_label_m2009',     'top',    'orange', (0, 0, -16)),
    ('top_label_cartridge', 'top',    'white',  (0, 0, -16)),
    ('top_namelabel',       'top',    'white',  (0, 0, 0)),   # cartridge.json: (0, 14, 0); kept seated, see below
    ('bottom_main',         'bottom', 'black',  (0, 0, 0)),
    ('bottom_namelabel',    'bottom', 'white',  (0, 0, 0)),
]
# The end-label halves stay seated in the far end wall: from this camera they would only be
# seen from behind (mirrored text floating beside the shells).
PARTS = PARTS + [
]
holder.location += Vector(GROUP['pcb']) * MM * EXPLODE

case_objs = []
for part, grp, col, own in PARTS:
    path = os.path.join(CASE, f'p2000t-m2009-{part}.stl')
    bpy.ops.object.select_all(action='DESELECT')
    bpy.ops.wm.stl_import(filepath=path)
    o = bpy.context.selected_objects[0]
    o.name = part
    me = o.data
    bm = bmesh.new(); bm.from_mesh(me)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-4)
    bm.to_mesh(me); bm.free()
    me.transform(Matrix.Scale(MM, 4))                    # mm -> m, print frame kept as object frame
    for p in me.polygons:
        p.use_smooth = True
    me.set_sharp_from_angle(angle=math.radians(30))
    me.materials.clear(); me.materials.append(PLA[col])
    parent_to(o, asm)
    if grp == 'bottom':                                   # print -> case frame: (-x, y, 20 - z)
        o.rotation_euler = (0, math.pi, 0)
        o.location = (0, 0, 20 * MM)
    o['closed_loc'] = list(o.location)                  # assembled position (for close=)
    o.location = Vector(o.location) + (Vector(GROUP[grp]) + Vector(own)) * MM * EXPLODE
    case_objs.append(o)

# rest the lowest part on the floor
vl.update()
allmesh = [o for o in scene.objects if o.type == 'MESH']
pts = [o.matrix_world @ Vector(c) for o in allmesh for c in o.bound_box]
zmin = min(p.z for p in pts)
asm.location.z = -zmin
vl.update()
pts = [o.matrix_world @ Vector(c) for o in allmesh for c in o.bound_box]
lo = Vector([min(p[i] for p in pts) for i in range(3)])
hi = Vector([max(p[i] for p in pts) for i in range(3)])
ctr = (lo + hi) / 2
print('SCENE BBOX mm', [round(v * 1000, 1) for v in lo], [round(v * 1000, 1) for v in hi])

# turntable: the whole assembly turns once about a vertical axis through its centre, over
# frames 1..TT (frame TT + 1 would equal frame 1, so the clip loops). The camera is fitted to
# the cylinder the parts sweep, so nothing crops at any angle.
if TT:
    bpy.context.preferences.edit.keyframe_new_interpolation_type = 'LINEAR'
    piv = Vector((ctr.x, ctr.y, 0))
    rad = max(math.hypot(p.x - piv.x, p.y - piv.y) for p in pts)
    tt = bpy.data.objects.new('Turntable', None); scene.collection.objects.link(tt)
    tt.location = piv
    vl.update()
    asm.parent = tt
    asm.matrix_parent_inverse = tt.matrix_world.inverted()
    tt.rotation_euler = (0, 0, 0); tt.keyframe_insert('rotation_euler', index=2, frame=1)
    tt.rotation_euler = (0, 0, 2 * math.pi * TURNS)
    tt.keyframe_insert('rotation_euler', index=2, frame=TT * TURNS + 1)
    if CLOSE:
        # the last turn closes the cartridge: the parts ease from their exploded positions to
        # the assembled ones over its first 3/4, then it turns closed for the rest
        bpy.context.preferences.edit.keyframe_new_interpolation_type = 'BEZIER'
        f0 = TT * (TURNS - 1) + 1
        f1 = f0 + round(TT * 0.75)
        for o in case_objs:
            o.keyframe_insert('location', frame=f0)
            o.location = Vector(o['closed_loc'])
            o.keyframe_insert('location', frame=f1)
        print('CLOSE frames', f0, '->', f1)
    scene.frame_set(1)
    ctr = Vector((piv.x, piv.y, (lo.z + hi.z) / 2))
    pts = [Vector((piv.x + rad * math.cos(t), piv.y + rad * math.sin(t), z))
           for t in [2 * math.pi * i / 48 for i in range(48)] for z in (lo.z, hi.z)]
    print('TURNTABLE radius mm', round(rad * 1000, 1), 'frames', TT)

# ================================================================ studio
bm = bmesh.new()
W, R, D = 2.0, 0.40, 1.0
prof = [(-D, 0.0)]
for i in range(25):
    a = -math.pi / 2 + (math.pi / 2) * i / 24
    prof.append((0.40 + R * math.cos(a), R + R * math.sin(a)))
prof.append((0.40 + R, 1.4))
rows = [(bm.verts.new((-W / 2, y, z)), bm.verts.new((W / 2, y, z))) for y, z in prof]
for (a0, a1), (b0, b1) in zip(rows, rows[1:]):
    bm.faces.new((a0, a1, b1, b0))
me = bpy.data.meshes.new('Backdrop'); bm.to_mesh(me); bm.free()
for p in me.polygons: p.use_smooth = True
floor = bpy.data.objects.new('Backdrop', me); scene.collection.objects.link(floor)
floor.rotation_euler.z = math.pi                     # wall at -Y, behind the subject
floor.data.materials.append(principled('Backdrop', (0.12, 0.12, 0.125), rough=0.6, spec=0.3))

def area(name, loc, size, power, color=(1, 1, 1), size_y=None, target=None):
    Ld = bpy.data.lights.new(name, 'AREA')
    Ld.shape = 'RECTANGLE'; Ld.size = size; Ld.size_y = size_y or size
    Ld.energy = power; Ld.color = color
    o = bpy.data.objects.new(name, Ld); scene.collection.objects.link(o)
    o.location = loc
    d = Vector(target if target else ctr) - Vector(loc)
    o.rotation_euler = d.to_track_quat('-Z', 'Y').to_euler()
    return o

# camera sits at +Y (connector end, so the cover text reads upright), swung towards +X (USB side)
AZ, EL = math.radians(float(OPTS.get('az', 34))), math.radians(float(OPTS.get('el', 27)))
area('Key',       ( 0.42,  0.30, 0.55), 0.40, 4.5, (1.0, 0.97, 0.93), size_y=0.28)
area('Fill',      (-0.45,  0.25, 0.25), 0.35, 1.4, (0.92, 0.96, 1.0))
area('Rim',       ( 0.32, -0.42, 0.32), 0.60, 2.0, size_y=0.08)
area('Kicker',    ( 0.40, -0.30, 0.18), 0.30, 0.8, size_y=0.10)
area('Top',       ( 0.00,  0.00, 0.75), 0.60, 1.2)

world = bpy.data.worlds.new('World'); scene.world = world
world.use_nodes = True
wn = world.node_tree; wn.nodes.clear()
wo = wn.nodes.new('ShaderNodeOutputWorld')
env = wn.nodes.new('ShaderNodeTexEnvironment')
try:
    env.image = bpy.data.images.load(HDRI)
except Exception as e:
    print('HDRI load failed', e)
bg = wn.nodes.new('ShaderNodeBackground'); bg.inputs['Strength'].default_value = 0.05
wn.links.new(env.outputs[0], bg.inputs[0])
bg2 = wn.nodes.new('ShaderNodeBackground'); bg2.inputs['Color'].default_value = (0.02, 0.02, 0.022, 1)
lp = wn.nodes.new('ShaderNodeLightPath')
mx = wn.nodes.new('ShaderNodeMixShader')
wn.links.new(lp.outputs['Is Camera Ray'], mx.inputs[0])
wn.links.new(bg.outputs[0], mx.inputs[1]); wn.links.new(bg2.outputs[0], mx.inputs[2])
wn.links.new(mx.outputs[0], wo.inputs[0])

# ================================================================ camera
cam_d = bpy.data.cameras.new('Cam'); cam_d.lens = 85
cam = bpy.data.objects.new('Cam', cam_d); scene.collection.objects.link(cam)
scene.camera = cam
scene.render.resolution_x, scene.render.resolution_y = RX, RY
scene.render.resolution_percentage = 100
dirv = Vector((math.sin(AZ) * math.cos(EL), math.cos(AZ) * math.cos(EL), math.sin(EL)))
cam.rotation_euler = (-dirv).to_track_quat('-Z', 'Y').to_euler()
cam.location = ctr + dirv * 0.8
vl.update()
coords = []
for p in pts:
    coords.extend(p)
loc, _ = cam.camera_fit_coords(bpy.context.evaluated_depsgraph_get(), coords)
cam.location = ctr + (Vector(loc) - ctr) * (1.06 if TT else 1.15)
cam_d.dof.use_dof = True
cam_d.dof.focus_distance = (cam.location - ctr).length
cam_d.dof.aperture_fstop = 32
cam_d.clip_start = 0.01

# ================================================================ render settings
scene.render.engine = 'CYCLES'
prefs = bpy.context.preferences.addons['cycles'].preferences
prefs.compute_device_type = 'OPTIX'
prefs.get_devices()
for d in prefs.devices:
    d.use = (d.type == 'OPTIX')
cy = scene.cycles
cy.device = 'GPU'
cy.samples = SAMPLES
cy.use_adaptive_sampling = True
cy.adaptive_threshold = 0.0015
cy.adaptive_min_samples = min(512, SAMPLES)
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
scene.view_settings.view_transform = 'AgX'
scene.view_settings.look = 'AgX - Medium High Contrast'
scene.view_settings.exposure = 0.4
scene.render.image_settings.file_format = 'PNG'
scene.render.image_settings.color_depth = '16'
scene.render.filepath = OUT

if TT:
    scene.render.fps = int(OPTS.get('fps', 30))
    scene.frame_start, scene.frame_end = 1, TT * TURNS
    scene.frame_step = int(OPTS.get('step', 1))           # step > 1: a quick check of a few frames
    scene.render.use_persistent_data = True               # keep the scene on the GPU between frames
    scene.render.image_settings.color_depth = '8'
    scene.render.filepath = OUT                           # frame prefix; Blender appends 0001.png ...
if SAVE:
    bpy.ops.wm.save_as_mainfile(filepath=SAVE, compress=True)
if TT:
    bpy.ops.render.render(animation=True)
else:
    bpy.ops.render.render(write_still=True)
print('WROTE', OUT)
