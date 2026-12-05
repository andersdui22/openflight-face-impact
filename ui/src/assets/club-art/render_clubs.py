"""Generate original decorative club concepts, not measured club meshes.

Run with Blender 4.3: blender -b -t 6 -P render_clubs.py -- /tmp/of-club-renders
Then encode the transparent PNGs to WebP for the desktop visualizer.
"""
from pathlib import Path
import math
import sys

import bpy
from mathutils import Matrix, Vector

OUT = Path(sys.argv[sys.argv.index("--") + 1])
OUT.mkdir(parents=True, exist_ok=True)

# Heel to the right in this illustrative view. These are unitless, authored
# shapes; never import these dimensions into the calibration or the solver.
HEADS = {
    "driver": (
        [(-1.70, .12), (-1.49, .63), (-.85, .79), (.05, .72), (.87, .55), (1.39, .24),
         (1.40, -.25), (.93, -.55), (.23, -.66), (-.57, -.67), (-1.25, -.59), (-1.64, -.32)],
        .80, .16, 9, (.008, .016, .025), 1.32,
    ),
    "fairway-wood": (
        [(-1.65, .07), (-1.45, .48), (-.89, .61), (.05, .58), (.85, .44), (1.40, .15),
         (1.39, -.22), (.86, -.46), (.17, -.52), (-.57, -.54), (-1.26, -.46), (-1.55, -.29)],
        .62, .13, 8, (.009, .030, .047), 1.31,
    ),
    "hybrid": (
        [(-1.56, .12), (-1.37, .52), (-.87, .64), (-.26, .57), (.44, .44), (1.02, .38), (1.35, .11),
         (1.31, -.34), (.80, -.49), (.00, -.54), (-.68, -.54), (-1.18, -.43), (-1.48, -.21)],
        .41, .085, 9, (.022, .037, .043), 1.21,
    ),
    "iron": (
        [(-1.52, -.29), (-1.58, .50), (-1.43, .69), (-.97, .68), (-.23, .53), (.38, .36), (1.12, .29),
         (1.42, .20), (1.36, -.22), (.94, -.48), (.29, -.55), (-.50, -.59), (-1.14, -.54)],
        .18, .032, 10, (.16, .19, .23), 1.28,
    ),
    "wedge": (
        [(-1.45, -.28), (-1.53, .41), (-1.26, .74), (-.76, .77), (-.07, .59), (.58, .37), (1.09, .29),
         (1.35, .18), (1.26, -.28), (.90, -.54), (.16, -.62), (-.63, -.65), (-1.17, -.55)],
        .22, .029, 13, (.19, .20, .22), 1.19,
    ),
}


def material(name, color, roughness, metallic, brushed=False):
    m = bpy.data.materials.new(name)
    m.diffuse_color = (*color, 1)
    m.use_nodes = True
    b = m.node_tree.nodes.get("Principled BSDF")
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Roughness"].default_value = roughness
    b.inputs["Metallic"].default_value = metallic
    if brushed:
        b.inputs["Anisotropic"].default_value = .47
        nodes, links = m.node_tree.nodes, m.node_tree.links
        coordinate = nodes.new("ShaderNodeTexCoord")
        stretch = nodes.new("ShaderNodeVectorMath")
        stretch.operation = "MULTIPLY"
        stretch.inputs[1].default_value = (1, 200, 1)
        links.new(coordinate.outputs["Object"], stretch.inputs[0])
        noise = nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = 7.0
        noise.inputs["Detail"].default_value = 2.0
        links.new(stretch.outputs[0], noise.inputs["Vector"])
        bump = nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = .18
        bump.inputs["Distance"].default_value = .007
        links.new(noise.outputs["Fac"], bump.inputs["Height"])
        links.new(bump.outputs["Normal"], b.inputs["Normal"])
    return m


def smooth_points(points, count=9):
    vertices = []
    for i, p1 in enumerate(points):
        p0, p2, p3 = (points[(i + j) % len(points)] for j in (-1, 1, 2))
        for j in range(count):
            t = j / count
            vertices.append(tuple(
                .5 * (2*b + (-a+c)*t + (2*a-5*b+4*c-d)*t*t + (-a+3*b-3*c+d)*t*t*t)
                for a, b, c, d in zip(p0, p1, p2, p3)
            ))
    return vertices


def face_z(x, y, convex):
    return convex * (1 - (x/1.76)**2 - (y/.86)**2)


def install_head(poly, depth, convex, colors):
    # Separate crown, polished fillet, and impact surface bands with smooth normals.
    rings = [
        (.007, 0), (.16, 0), (.32, 0), (.50, 0), (.68, 0), (.84, 0), (.935, 0),
        (.971, -.007), (.991, -.023), (1.0, -.048), (.999, -.076),
        (.979, -.13), (.952, -(.13 + depth*.18)), (.854, -depth*.61),
        (.620, -depth*.91), (.34, -depth), (.01, -depth),
    ]
    n = len(poly)
    v = [(x*scale, y*scale, face_z(x*scale, y*scale, convex)+z)
         for scale, z in rings for x, y in poly]
    f = [(0, *range(n-1, 0, -1))]
    ids = [0]
    for ring in range(len(rings)-1):
        for i in range(n):
            a, b = ring*n+i, ring*n+(i+1)%n
            f.append((a, b, b+n, a+n))
            ids.append(0 if ring < 6 else 1 if ring < 10 else 2)
    f.append(tuple(range(len(v)-n, len(v))))
    ids.append(2)
    mesh = bpy.data.meshes.new("Decorative sculpted golf head")
    mesh.from_pydata(v, [], f)
    mesh.update()
    obj = bpy.data.objects.new("Club head", mesh)
    bpy.context.collection.objects.link(obj)
    for m in colors:
        mesh.materials.append(m)
    for p, idx in zip(mesh.polygons, ids):
        p.use_smooth = True
        p.material_index = idx
    return obj


def intersections(poly, y):
    edges = list(zip(poly, poly[1:]+poly[:1]))
    return sorted(a[0]+(b[0]-a[0])*(y-a[1])/(b[1]-a[1])
                  for a, b in edges if (a[1] <= y < b[1]) or (b[1] <= y < a[1]))


def engravings(poly, convex, count, matte, iron):
    lower, upper = min(y for _, y in poly), max(y for _, y in poly)
    # Fine translated lines follow the artistic bulge. No target/grid is baked in.
    v, f = [], []
    for g in range(count):
        y = lower*.80 + (upper*.58-lower*.80)*g/(count-1)
        boundaries = intersections(poly, y)
        if len(boundaries) < 2:
            continue
        inset = .13 + (.02 if iron else .10)
        left, right = max(-1.30, boundaries[0]+inset), min(.96, boundaries[-1]-inset)
        width = .011 if iron else .015
        for segment in range(73):
            u = segment/72
            x = left+(right-left)*u
            fade = max(.10, min(1., segment/3, (72-segment)/3))
            base = len(v)
            for delta in (-.5, .5):
                yy = y+delta*width*fade
                v.append((x, yy, face_z(x, yy, convex)+.005))
            if segment:
                f.append((base-2, base, base+1, base-1))
    mesh = bpy.data.meshes.new("Face grooves")
    mesh.from_pydata(v, [], f)
    mesh.update()
    grooves = bpy.data.objects.new("Recess-style face scorelines", mesh)
    bpy.context.collection.objects.link(grooves)
    mesh.materials.append(matte)


def taper(name, base, top, r0, r1, m, bevel=.015):
    base, top = Vector(base), Vector(top)
    bpy.ops.mesh.primitive_cone_add(
        vertices=64, radius1=r0, radius2=r1, depth=(top-base).length, location=(top+base)/2,
    )
    obj = bpy.context.object
    obj.name = name
    obj.rotation_mode = "QUATERNION"
    obj.rotation_quaternion = (top-base).to_track_quat("Z", "Y")
    obj.data.materials.append(m)
    for p in obj.data.polygons:
        p.use_smooth = len(p.vertices) == 4
    mod = obj.modifiers.new("Soft metal edges", "BEVEL")
    mod.width, mod.segments = bevel, 3


def lamp(name, position, energy, size, size_y, color):
    data = bpy.data.lights.new(name, "AREA")
    data.shape, data.energy, data.size, data.size_y = "RECTANGLE", energy, size, size_y
    data.color = color
    obj = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(obj)
    obj.location = position
    obj.rotation_euler = (Vector((0, 0, 0)) - obj.location).to_track_quat("-Z", "Y").to_euler()


def render(name, points, depth, convex, count, color, heel):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    steel = name in ("iron", "wedge")
    face = material("Satin milled hitting face", (.36, .41, .47) if steel else (.11, .13, .165), .31, .88, True)
    rim = material("Polished face fillet", (.48, .53, .59) if steel else (.12, .18, .25), .22, .94)
    body = material("Forged body" if steel else "Low-gloss crown", color, .30 if steel else .28, .84 if steel else .48)
    dark = material("Darkened scorelines", (.035, .044, .052) if steel else (.019, .025, .04), .53, .55)
    graphite = material("Shaft and ferrule", (.023, .028, .037), .25, .48)
    poly = smooth_points(points)
    install_head(poly, depth, convex, (face, rim, body))
    engravings(poly, convex, count, dark, steel)
    taper("Satin hosel", (heel-.05, -.13, -.125), (heel+.33, .77, -.13), .226 if steel else .20, .142, rim)
    taper("Ferrule", (heel+.326, .755, -.13), (heel+.397, .945, -.13), .143, .106, graphite, .009)
    taper("Shaft", (heel+.397, .945, -.13), (heel+.52, 1.29, -.13), .106, .089, face if steel else graphite, .005)

    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.samples = 32
    sc.cycles.use_denoising = False
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGBA"
    sc.render.film_transparent = True
    sc.render.resolution_x = 864
    sc.render.resolution_y = 576
    sc.render.resolution_percentage = 100
    sc.world = bpy.data.worlds.new("Soft grey studio")
    sc.world.use_nodes = True
    sc.world.node_tree.nodes.get("Background").inputs[0].default_value = (.31, .38, .50, 1)
    sc.world.node_tree.nodes.get("Background").inputs[1].default_value = .44
    sc.view_settings.view_transform = "AgX"

    lamp("Main softbox", (-1.8, 3.6, 4.6), 690, 6, 2.1, (.88, .94, 1))
    lamp("Fill softbox", (-2.4, -2.7, 4.8), 210, 4.5, 1.4, (1, .92, .79))
    lamp("Edge kicker", (3.4, 1.0, 2.0), 365, 2.3, 5, (.73, .87, 1))
    lamp("Crown light", (0.9, 3.6, -1.6), 300, 3.5, 1.7, (.66, .79, 1))

    cam = bpy.data.cameras.new("Front presentation, uncalibrated")
    cam.type, cam.ortho_scale = "ORTHO", 4.42
    obj = bpy.data.objects.new("Camera", cam)
    bpy.context.collection.objects.link(obj)
    obj.location = (.61, .65, 8)
    back = (obj.location - Vector((.04, .20, 0))).normalized()
    right = Vector((0, 1, 0)).cross(back).normalized()
    obj.rotation_euler = Matrix((right, back.cross(right), back)).transposed().to_euler()
    sc.camera = obj
    sc.render.filepath = str(OUT / (name + ".png"))
    bpy.ops.render.render(write_still=True)


for family, args in HEADS.items():
    render(family, *args)
