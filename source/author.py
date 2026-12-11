"""Wave 60 myocardial microvascular teaching volume, adapted from the Wave 59 enteric wall producer.
Copyright (c) 2026 Timothy Charles Holborn
CC BY-NC-ND 4.0 https://creativecommons.org/licenses/by-nc-nd/4.0/
"""

from datetime import datetime, timezone
from hashlib import sha256
from math import cos, exp, pi, sin
from pathlib import Path
from struct import unpack_from
from time import sleep
import json
import os
import subprocess


HERE = Path(__file__).resolve().parent
SYNTH = Path(r"C:\github\synth\target-prod\debug\synth.exe")
SYNTH_SHA = "8f482ddbda9bf10644d927b88e6f6a25159f6f4ace2f8bcd087a06382a177e04"
JOB = "CARD-MICRO"
NS = "https://schema.qualiadb.org/medical-atlas#"
ASSET_IRI = "urn:qualia:anatomy:medical-atlas:cardiac:adult-reference:adult-myocardial-arteriole-capillary-venule-anastomotic-bed:r2"
SLUG = ASSET_IRI.rsplit(":", 2)[-2]
RUN = "canonical"
EXPORT = HERE / RUN / "export"
PREVIEW = HERE / RUN / "preview"
BUNDLE = HERE / RUN / f"{SLUG}.hmc"
STRICT = HERE / RUN / "strict" / f"{SLUG}.hmc"
SOURCE = HERE / RUN / "source"
Q42_UNIQUE = SOURCE / f"{SLUG}.q42"
HEARTBEAT_LOCAL = HERE / "heartbeat.txt"
HANDOFF_NAME = "producer-handoff.json"
VAULT_FMA = Path(r"C:\github\ontology\biomedical\FMA\fma.q42")
VAULT_UBERON = Path(r"C:\github\ontology\biomedical\uberon\uberon.q42")
FMA = "http://purl.org/sig/ont/fma/"
UBERON = "http://purl.obolibrary.org/obo/UBERON_"
REFERENCES = {
    VAULT_FMA: {FMA+"fma86084": "Systemic capillary bed of heart", FMA+"fma63182": "Arteriole", FMA+"fma63194": "Capillary", FMA+"fma63191": "Postcapillary venule"},
    VAULT_UBERON: {UBERON+"0002349": "myocardium", UBERON+"0001980": "arteriole", UBERON+"0001982": "capillary", UBERON+"0035428": "postcapillary venule"},
}
COPYRIGHT = "Copyright (c) 2026 Timothy Charles Holborn"
LICENSE = "CC BY-NC-ND 4.0"
LICENSE_IRI = "https://creativecommons.org/licenses/by-nc-nd/4.0/"
RIGHTS = {"copyright": COPYRIGHT, "license": LICENSE, "licenseIri": LICENSE_IRI}
WALL = ASSET_IRI + "#microvascular-wall"
LUMEN = ASSET_IRI + "#arteriolar-capillary-microvascular-lumen"
NEURAL = ASSET_IRI + "#postcapillary-venular-lumen"
NAMED_CAVITY_FRAGMENTS = tuple(iri[len(ASSET_IRI):] for iri in (LUMEN, NEURAL))
ROLL = 35.0*pi/180.0
PLANES = {
    "transverse-microbed": [0.0, 1.0, 0.0, 0.0],
    "longitudinal-anastomosis": [sin(ROLL), 0.0, cos(ROLL), 0.0],
    "oblique-capillary-plexus": [0.286761225*sin(ROLL), 0.958, 0.286761225*cos(ROLL), -0.02088],
}
CUT_IRIS = dict(zip(PLANES, (LUMEN, LUMEN, NEURAL)))
N_THETA = 56
MIN_TRIANGLES, MIN_WALL, MIN_LUMEN = 4500, 200, 350
HALF = 0.0252
LOOP_HALF = 0.0185
LOOP_SPAN = 0.0094

OVERLAY_INPUTS = (
    ("source.vibe", "vibe", "source.vibe"),
    ("source-register.json", "json", "source-register.json"),
    ("landmarks.json", "json", "landmarks.json"),
    ("element.n3", "n3", "element.n3"),
    ("element.q42", "q42", "element.q42"),
    (f"{SLUG}.q42", "q42", f"{SLUG}.q42"),
    ("element.shacl.ttl", "ttl", "element.shacl.ttl"),
    ("element.shex", "text", "element.shex"),
    ("partonomy-rules.n3", "n3", "partonomy-rules.n3"),
    ("authorship.n3", "n3", "authorship.n3"),
    ("manifest.q42.yaml", "yaml", "manifest.q42.yaml"),
    ("species.md", "text", "species.md"),
)


def heartbeat():
    SOURCE.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).isoformat()
    HEARTBEAT_LOCAL.write_text(stamp + "\n", encoding="utf-8")

def sha(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def pin(path, expected=None):
    actual = sha(path)
    if expected and actual != expected:
        raise SystemExit(f"digest mismatch {path}\n expected {expected}\n actual   {actual}")
    return {"path": Path(path).as_posix(), "sha256": actual, "bytes": Path(path).stat().st_size}


def write_text(path, text, overwrite=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        prior = path.read_text(encoding="utf-8")
        if prior != text and not overwrite:
            raise SystemExit(f"refusing to overwrite differing {path}")
        if prior == text:
            return pin(path)
    path.write_text(text, encoding="utf-8", newline="\n")
    return pin(path)


def write_json(path, doc, overwrite=False):
    return write_text(path, json.dumps({"rights": RIGHTS, **doc}, indent=2, ensure_ascii=False) + "\n", overwrite=overwrite)


def fmt(value):
    text = f"{value:.9f}".rstrip("0").rstrip(".")
    if text == "-0":
        return "0"
    return text


def stations(half, count):
    if count == 1:
        return (0.0,)
    return tuple(-half + 2.0 * half * i / (count - 1) for i in range(count))


def reference_loop_center(beta):
    return (
        LOOP_SPAN*sin(beta) + 0.00045*sin(2*beta) + 0.00065*cos(beta),
        -LOOP_HALF*cos(beta),
        0.00040*sin(2*beta),
    )


def world_point(x, y, z):
    # Lift the collector away from the longitudinal section so the window opens to exterior.
    depth = z + 0.0065*exp(-((y - 0.020)/0.0075)**4)
    return x*cos(ROLL) + depth*sin(ROLL), y, -x*sin(ROLL) + depth*cos(ROLL)


def loop_center(beta):
    return world_point(*reference_loop_center(beta))


def loop_ring(beta, outer=False):
    """A periodic, asymmetric lumen with widened feeding and collecting junctions."""
    x, y, z = reference_loop_center(beta)
    dx = LOOP_SPAN*cos(beta) + 0.00090*cos(2*beta) - 0.00065*sin(beta)
    dy = LOOP_HALF*sin(beta)
    norm = (dx*dx + dy*dy)**0.5
    nx, ny = dy/norm, -dx/norm
    lower = max(0.0, cos(beta))**9
    upper = max(0.0, -cos(beta))**8
    ddx = -LOOP_SPAN*sin(beta) - 0.0018*sin(2*beta) - 0.00065*cos(beta)
    ddy = LOOP_HALF*cos(beta)
    curvature_radius = norm**3 / max(1e-12, abs(dx*ddy - dy*ddx))
    radius = min(0.00185 + 0.00145*lower + 0.00165*upper, 0.70*curvature_radius)
    depth = 0.00165 + 0.00135*lower + 0.0011*upper
    if outer:
        wall_radial = 0.00112 + 0.00027*lower + 0.00043*upper + 0.00024*sin(beta)
        wall_depth = 0.00130 + 0.00035*lower + 0.00058*upper + 0.00018*sin(beta)
        radius = min(radius + wall_radial, 0.89*curvature_radius)
        depth += wall_depth
    return [
        world_point(x + nx*radius*cos(theta), y + ny*radius*cos(theta), z + depth*sin(theta))
        for theta in (2*pi*i/24 for i in range(24))
    ]


def network_stations(lo, hi, count):
    return tuple(lo + (hi-lo)*i/(count-1) for i in range(count))


def vibe_sections(rings):
    rows = []
    for ring_pts in rings:
        body = ",".join("[" + ",".join(fmt(axis) for axis in point) + "]" for point in ring_pts)
        rows.append("[" + body + "]")
    return ",\n".join(rows)


def loft_invoke(name, sections, interpolation="cubic", caps=True):
    return f"""let {name} = capability.invoke("hypermedia.manifold.loft", {{
    sections: [
{sections}
    ],
    interpolation: "{interpolation}",
    samples: 2,
    caps: {str(caps).lower()}
}});"""


def difference_invoke(name, a, b):
    return f"""let {name} = capability.invoke("hypermedia.manifold.boolean_3d", {{
    a: {a}, b: {b}, op: "difference"
}});"""


def seal_invoke(name, lumen_iri):
    refinement = (
        [[-0.005, -0.020, -0.003], [0.006, -0.015, 0.003]]
        if lumen_iri == LUMEN else
        [[-0.005, 0.016, -0.003], [0.004, 0.022, 0.003]]
    )
    return f"""let {name} = capability.invoke("hypermedia.manifold.seal_sdf_brick_10d", {{
    mesh: wall_mesh,
    entity_iri: "{ASSET_IRI}",
    wall_iri: "{WALL}",
    lumen_iri: "{lumen_iri}",
    resolution: {56 if lumen_iri == LUMEN else 48},
    padding: 0.004,
    refinement_bounds: {refinement},
    narrow_band_voxels: 4.0
}});"""


def cavity_surface_topology(mesh):
    """Audit welded inline triangles for a closed lumen with one anastomotic loop."""
    from collections import Counter, defaultdict

    flags, _, vertices, triangles = unpack_from("<HHII", mesh)
    positions = [unpack_from("<HHH", mesh, 40 + 6*i) for i in range(vertices)]
    width = 6 if flags & 1 else 12
    fmt = "<HHH" if flags & 1 else "<III"
    faces = []
    neighbor = defaultdict(set)
    for i in range(triangles):
        ids = unpack_from(fmt, mesh, 40 + 6*vertices + width*i)
        face = tuple(positions[j] for j in ids)
        if len(set(face)) < 3:
            continue
        faces.append(face)
        a, b, c = face
        neighbor[a].update((b, c))
        neighbor[b].update((a, c))
        neighbor[c].update((a, b))
    groups = {}
    while neighbor:
        root = next(iter(neighbor))
        pending = [root]
        while pending:
            cur = pending.pop()
            if cur in neighbor:
                pending.extend(neighbor.pop(cur))
                groups[cur] = root
    by_group = defaultdict(list)
    for face in faces:
        by_group[groups[face[0]]].append(face)

    summaries = []
    for faces in by_group.values():
        verts = set()
        edges = Counter()
        volume6 = 0
        for a, b, c in faces:
            verts.update((a, b, c))
            edges.update(sorted_edge for sorted_edge in (tuple(sorted(e)) for e in ((a, b), (b, c), (c, a))))
            volume6 += (
                a[0]*(b[1]*c[2] - b[2]*c[1])
                + a[1]*(b[2]*c[0] - b[0]*c[2])
                + a[2]*(b[0]*c[1] - b[1]*c[0])
            )
        summaries.append({
            "faces": len(faces), "eulerCharacteristic": len(verts) - len(edges) + len(faces),
            "nonTwoSidedEdges": sum(incidence != 2 for incidence in edges.values()),
            "signedVolume6Quantized": volume6,
        })
    summaries.sort(key=lambda item: abs(item["signedVolume6Quantized"]), reverse=True)
    return summaries

def baked_path_check(mesh):
    """Verify open centre paths and intervening wall using the sealed inline mesh."""
    flags, _, vertices, triangles = unpack_from("<HHII", mesh)
    low = unpack_from("<fff", mesh, 12)
    high = unpack_from("<fff", mesh, 24)
    vertices_xyz = [
        tuple(lo + (hi - lo)*sample/65535 for lo, hi, sample in zip(low, high, unpack_from("<HHH", mesh, 40 + 6*i)))
        for i in range(vertices)
    ]
    width, fmt = (6, "<HHH") if flags & 1 else (12, "<III")
    faces = [
        tuple(vertices_xyz[k] for k in unpack_from(fmt, mesh, 40 + 6*vertices + width*i))
        for i in range(triangles)
    ]

    def wall_at(point):
        x, y, z = point
        hits = []
        for (ax, ay, az), (bx, by, bz), (cx, cy, cz) in faces:
            if not (min(ax, bx, cx) <= x <= max(ax, bx, cx) and min(ay, by, cy) <= y <= max(ay, by, cy)):
                continue
            det = (by - cy)*(ax - cx) + (cx - bx)*(ay - cy)
            if abs(det) < 1e-15:
                continue
            u = ((by - cy)*(x - cx) + (cx - bx)*(y - cy))/det
            v = ((cy - ay)*(x - cx) + (ax - cx)*(y - cy))/det
            if min(u, v, 1 - u - v) >= -1e-8:
                hit = u*az + v*bz + (1 - u - v)*cz
                if hit > z:
                    hits.append(hit)
        hits.sort()
        unique = [hit for i, hit in enumerate(hits) if i == 0 or hit - hits[i-1] > 1e-7]
        return bool(len(unique) % 2)

    paths = {
        "arteriolarJunction": [loop_center(beta) for beta in network_stations(-0.18, 0.18, 41)],
        "rightCapillaryPath": [loop_center(beta) for beta in network_stations(0.18, pi-0.18, 181)],
        "venularJunction": [loop_center(beta) for beta in network_stations(pi-0.18, pi+0.18, 41)],
        "leftCapillaryPath": [loop_center(beta) for beta in network_stations(pi+0.18, 2*pi-0.18, 181)],
    }
    barriers = [
        tuple((a+b)/2 for a, b in zip(loop_ring(beta)[6], loop_ring(beta, outer=True)[6]))
        for beta in network_stations(0.05, 2*pi-0.05, 64)
    ]
    metrics = {
        label: {"samples": len(points), "wallHits": sum(wall_at(point) for point in points)}
        for label, points in paths.items()
    }
    wall_samples = sum(wall_at(point) for point in barriers)
    # The two paths must remain distinct between their independently open junctions.
    return {"routes": metrics, "shellWallSamples": wall_samples, "requiredWallSamples": len(barriers),
            "pass": all(m["wallHits"] == 0 for m in metrics.values()) and wall_samples == len(barriers)}

def identity_from_10d(path):
    data = Path(path).read_bytes()
    if data[:6] != b"10d\0\2\0":
        raise SystemExit(f"not a v2 10d: {path}")
    table, count = unpack_from("<II", data, 56)
    sections = {}
    for j in range(count):
        row = table + 24 * j
        kind = data[row]
        offset, size = unpack_from("<II", data, row + 4)
        sections[kind] = data[offset : offset + size]
    mid = sections.get(15, b"")
    fields = {}
    for j in range(112, len(mid), 48):
        kind = unpack_from("<H", mid, j + 8)[0]
        section = unpack_from("<I", mid, j + 20)[0]
        offset, size = unpack_from("<QQ", mid, j + 28)
        fields.setdefault(kind, []).append(sections.get(section, b"")[offset : offset + size])
    holo = fields.get(0x306, [b""])[0]
    sdfb = fields.get(0x307, [b""])[0]
    cbld = fields.get(0x305, [b""])[0]
    mesh = sections.get(1, b"")
    mesh_vertices = unpack_from("<I", mesh, 4)[0] if len(mesh) >= 12 else 0
    mesh_triangles = unpack_from("<I", mesh, 8)[0] if len(mesh) >= 12 else 0
    blob = data
    return {
        "sha256": sha256(data).hexdigest(),
        "archetype_entity_id": mid[16:32].hex() if len(mid) >= 32 else None,
        "bytes": len(data),
        "typed": {f"0x{kind:03x}": len(payloads) for kind, payloads in sorted(fields.items())},
        "section_types": {f"0x{kind:02x}": len(payload) for kind, payload in sorted(sections.items())},
        "has_sdfb": 0x307 in fields or 24 in sections,
        "has_holo": 0x306 in fields and holo[:4] == b"HOLO",
        "has_cbld": 0x305 in fields,
        "has_aref": 0x301 in fields,
        "has_iovr": 0x302 in fields,
        "has_inst": 0x303 in fields,
        "has_skl2": sections.get(0x10, b"").startswith(b"SKL2"),
        "holo_magic": holo[:4].decode("ascii", errors="replace") if holo else None,
        "sdfb_magic": sdfb[:4].decode("ascii", errors="replace") if sdfb else (
            sections.get(24, b"")[:4].decode("ascii", errors="replace") if 24 in sections else None
        ),
        "cbld_magic": cbld[:4].decode("ascii", errors="replace") if cbld else None,
        "inline_mesh": 1 in sections,
        "mesh_vertex_count": mesh_vertices,
        "mesh_triangle_count": mesh_triangles,
        "cavityIris": {iri: any(iri.encode("utf-8") in payload for payload in fields.get(0x305, [])) for iri in (LUMEN, NEURAL)},
        "closedComponents": cavity_surface_topology(mesh),
        "patencySample": baked_path_check(mesh),
    }


def gpu_busy(text):
    lowered = (text or "").lower()
    return any(
        token in lowered
        for token in (
            "gpu busy",
            "gpu is busy",
            "device busy",
            "resource busy",
            "slot busy",
            "in use by another",
            "vk_error_device_lost",
            "vk_not_ready",
            "failed to create device",
            "queue is busy",
        )
    )


def native(cwd, args, log=None, timeout=3600, check=True, gpu=False):
    heartbeat()
    if sha(SYNTH) != SYNTH_SHA:
        raise SystemExit("synth.exe digest is not 0.0.41.21")
    env = os.environ.copy()
    env["SYNTH_INPUT_ROOT"] = r"C:\github"
    output_root = Q42_UNIQUE.parent if args[0] == "compile" else HERE
    env["SYNTH_OUTPUT_ROOT"] = str(output_root)
    command = [str(SYNTH), *map(str, args)]
    delays = (0, 120, 180) if gpu else (0,)
    last = None
    for attempt, delay in enumerate(delays):
        heartbeat()
        if delay:
            sleep(delay)
        if log is None:
            result = subprocess.run(
                command, cwd=cwd, env=env, timeout=timeout, capture_output=True, encoding="utf-8"
            )
            text = (result.stdout or "") + "\n" + (result.stderr or "")
        else:
            log.parent.mkdir(parents=True, exist_ok=True)
            mode = "wb" if attempt == 0 else "ab"
            with log.open(mode) as handle:
                if attempt:
                    handle.write(f"\n--- GPU retry after {delay}s ---\n".encode("utf-8"))
                result = subprocess.run(
                    command, cwd=cwd, env=env, timeout=timeout, stdout=handle, stderr=subprocess.STDOUT
                )
            text = log.read_text(encoding="utf-8", errors="replace") if result.returncode else ""
        last = result
        if result.returncode == 0:
            return result
        if not gpu or not gpu_busy(text) or attempt == len(delays) - 1:
            if check:
                raise subprocess.CalledProcessError(result.returncode, command, output=text)
            return result
    return last


def package_dir():
    return HERE


def overlay_vibe():
    lumen_rings = [loop_ring(2*pi*i/48) for i in range(48)]
    lumen_rings.append(lumen_rings[0])
    outer_rings = [loop_ring(2*pi*i/48, outer=True) for i in range(48)]
    outer_rings.append(outer_rings[0])
    blocks = [
        f"// {COPYRIGHT}\n// {LICENSE} {LICENSE_IRI}",
        'requires [capability("capability.invoke")];',
        loft_invoke("wall_loft", vibe_sections(outer_rings), caps=False),
        '''let envelope = capability.invoke("hypermedia.manifold.realize_instances", {
    instances: {prototype: wall_loft, points: [[0.0, 0.0, 0.0]]}
});''',
        loft_invoke("lumen_loft", vibe_sections(lumen_rings), caps=False),
        '''let lumen = capability.invoke("hypermedia.manifold.realize_instances", {
    instances: {prototype: lumen_loft, points: [[0.0, 0.0, 0.0]]}
});''',
        difference_invoke("wall_mesh", "envelope", "lumen"),
        seal_invoke("sealed_primary", LUMEN),
        seal_invoke("sealed_secondary", NEURAL),
    ]
    joints = ",\n".join(
        f'''{{ iri: "{iri}", {parent} swing_twist_rad: [0.0, 0.0, 0.0, 0.0], solver_regime: 0,
               cortical_bmd_mg_cm3: 0.0, trabecular_bv_tv: 0.0, bone_length_m: 0.044,
               segment_mass_kg: 0.001, epistemic_tier: 6, observation_method: 0, confidence_q8: 128,
               flags: 0, provenance_assertion_idx: 0 }}'''
        for iri, parent in [(WALL, ""), (LUMEN, "parent: 0,"), (NEURAL, "parent: 0,")]
    )
    blocks.append(f'''let rigged = capability.invoke("hypermedia.kinetics.compile_skl2_rig", {{
    source: sealed_primary.asset, joints: [{joints}], loop_closures: []
}});''')
    files = [
        f'{{key: "{SLUG}.10d", resource: rigged.container_10d}}',
        f'{{key: "{SLUG}.sdfb", resource: sealed_primary.field}}',
        '{key: "microvascular-unrigged.10d", resource: sealed_primary.asset}',
        '{key: "postcapillary-venular-lumen.10d", resource: sealed_secondary.asset}',
        '{key: "postcapillary-venular-lumen.sdfb", resource: sealed_secondary.field}',
    ]
    for j, (name, plane) in enumerate(PLANES.items()):
        source = "sealed_primary.asset" if CUT_IRIS[name] == LUMEN else "sealed_secondary.asset"
        blocks.append(f'''let cut_{j} = capability.invoke("hypermedia.manifold.configure_interactive_cutaway", {{
    source: {source}, plane_abcd: {plane}
}});''')
        files.append(f'{{key: "sections/{name}.json", resource: cut_{j}.descriptor}}')
    for filename, kind, key in OVERLAY_INPUTS:
        folder = {"source.vibe": "authoring/", "source-register.json": "evidence/", "landmarks.json": "evidence/",
                  "authorship.n3": "rights/", "manifest.q42.yaml": "", "species.md": ""}.get(filename, "semantics/")
        files.append(f'{{key: "{folder}{filename}", kind: "{kind}", input: "{key}"}}')
    return "\n".join(blocks) + "\nlet mut asset = {files: [\n" + ",\n".join(files) + "\n]};\n"


def rights_comment(marker="#"):
    return f"{marker} {COPYRIGHT}\n{marker} {LICENSE} {LICENSE_IRI}\n"


def overlay_n3():
    return rights_comment() + f'''@prefix a: <{NS}> .
@prefix dct: <http://purl.org/dc/terms/> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
<{ASSET_IRI}> a a:MyocardialMicrovascularBed ;
    rdfs:label "Adult myocardial arteriole-capillary-venule bed" ;
    dct:license <{LICENSE_IRI}> ;
    a:anatomicalReference <{FMA}fma86084> ;
    a:anatomicalContext <{UBERON}0002349> ;
    dct:source <https://doi.org/10.1152/ajpheart.00486.2010> ;
    a:teachingGeometryScale 400 ;
    a:hasPart <{WALL}>, <{LUMEN}>, <{NEURAL}> .
<{WALL}> a a:VascularWall .
<{LUMEN}> a a:NamedCavity ;
    a:containedIn <{WALL}> ;
    a:anatomicalReference <{FMA}fma63182>, <{FMA}fma63194>, <{UBERON}0001980>, <{UBERON}0001982> ;
    a:anastomosesWith <{NEURAL}> .
<{NEURAL}> a a:NamedCavity ;
    a:containedIn <{WALL}> ;
    a:anatomicalReference <{FMA}fma63191>, <{UBERON}0035428> .
'''


def overlay_shacl():
    return rights_comment() + f'''@prefix a: <{NS}> .
@prefix sh: <http://www.w3.org/ns/shacl#> .
a:MicrovascularBedShape a sh:NodeShape ;
    sh:targetClass a:MyocardialMicrovascularBed ;
    sh:property [ sh:path a:hasPart ; sh:hasValue <{WALL}> ] ;
    sh:property [ sh:path a:hasPart ; sh:hasValue <{LUMEN}> ] ;
    sh:property [ sh:path a:hasPart ; sh:hasValue <{NEURAL}> ] .
a:MicrovascularCavityShape a sh:NodeShape ;
    sh:targetClass a:NamedCavity ;
    sh:property [ sh:path a:containedIn ; sh:hasValue <{WALL}> ; sh:maxCount 1 ] .
'''


def overlay_shex():
    return rights_comment() + f'''PREFIX a: <{NS}>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
a:MicrovascularBed {{ rdfs:label LITERAL ; a:hasPart IRI {{3}} }}
a:Cavity {{ a:containedIn IRI ; a:anatomicalReference IRI+ ; a:anastomosesWith @a:Cavity? }}
'''


def overlay_rules():
    return rights_comment() + f'''@prefix a: <{NS}> .
{{ ?bed a:hasPart ?wall . ?lumen a:containedIn ?wall . }} => {{ ?lumen a:containedIn ?bed . }} .
{{ ?arterial a:anastomosesWith ?venular . }} => {{ ?venular a:anastomosesWith ?arterial . }} .
'''


def overlay_species():
    return f'''# Adult human myocardial microvascular bed

{COPYRIGHT}  
{LICENSE} <{LICENSE_IRI}>

The adult-reference teaching volume models terminal arteriolar supply, capillary relief,
and a collecting postcapillary venular channel. Relative calibre and curvature are illustrative.
The two named regions are separately pickable. A periodically lofted lumen follows two independent capillary paths between
widened feeding and collecting junctions. The visible intervascular window is exterior to the closed vessel wall.
The collector curves away from the longitudinal section, which opens the intervascular window to the section exterior.
The teaching volume
uses a reversible enlargement of 400×. Divide each rendered coordinate by 400 for the
schematic physical-scale coordinate. The feeding-junction diameter on the teaching z axis is
6 mm in the teaching volume, corresponding to 15 µm on the physical-scale axis.
A human left-ventricular serial-section reconstruction reported a 15 µm arteriole
that divided into three branches. This teaching subunit represents a principal path
and one reconnecting branch. The article describes a larger microcirculatory unit
around 120 × 130 µm in cross section and 700 µm in length.
[Human capillary network reconstruction](https://doi.org/10.1152/ajpheart.00486.2010)
Clinical validation and whole-heart registration are pending.
'''


def overlay_manifest():
    sections = ", ".join(f"sections/{name}.json" for name in PLANES)
    return f'''schema: yaml-ld-q42/v2
id: {ASSET_IRI}
assetId: {ASSET_IRI}
asset_id: {ASSET_IRI}
job: {JOB}
jobId: {JOB}
type: MyocardialMicrovascularBed
revision: r2
qualityProfile: production16
nativeAuthoring: rework
frame:
  unit: metre
  handedness: right
  teachingToPhysicalScale: 0.0025
  calibrationReference: https://doi.org/10.1152/ajpheart.00486.2010
  x: anatomical left
  y: superior
  z: anterior
asset:
  geometry: {SLUG}.10d
  field: {SLUG}.sdfb
  sections: [{sections}]
sectionPlanes:
  transverse-microbed: {PLANES["transverse-microbed"]}
  longitudinal-anastomosis: {PLANES["longitudinal-anastomosis"]}
  oblique-capillary-plexus: {PLANES["oblique-capillary-plexus"]}
sectionNote: The longitudinal section follows the rolled limb plane and excludes the curved collecting junction.
  semantics: semantics/{SLUG}.q42
  elementSemantics: semantics/element.q42
  rights: rights/authorship.n3
strata:
  L0: Signed vascular wall and enclosed teaching lumens
  L1: SKL2 semantic anchors for the microvascular wall and both cavities
  L2: Compliant flow and tissue coupling pending
  L3: Blood-gas and solute kinetics pending
  L4: Arteriolar, capillary and postcapillary venular reference
  L5: Whole-body and ecological registration pending
  L6QuantumPhysics: Quantum physics outside the teaching scope
rights:
  copyright: {COPYRIGHT}
  license: {LICENSE}
  licenseIri: {LICENSE_IRI}
acceptance:
  clinicalReview: pending
  browserAndOpticalAppearance: pending
'''


def overlay_authorship():
    return rights_comment() + f'''@prefix dct: <http://purl.org/dc/terms/> .
@prefix a: <{NS}> .
<{ASSET_IRI}> dct:creator "Timothy Charles Holborn" ;
    dct:rights "{COPYRIGHT}" ; dct:license <{LICENSE_IRI}> ;
    a:authoredWith "Webizen AI Synth 0.0.41.21" .
'''


def vault_po(vault, iri):
    query = f"SELECT ?p ?o WHERE {{ <{iri}> ?p ?o }}"
    raw = native(HERE, ["sparql", "--vault", vault, "--query", query, "--format", "json", "--limit", "96"])
    facts = json.loads(raw.stdout)
    bindings = facts.get("bindings", [])
    labels = []
    for row in bindings:
        pred = str(row.get("?p", ""))
        obj = str(row.get("?o", "")).removesuffix("@en")
        if (
            pred.endswith("#label")
            or pred.endswith("/label")
            or pred.endswith("preferred_name")
            or pred.endswith("synonym")
            or pred.endswith("hasExactSynonym")
        ):
            labels.append(obj)
    return {
        "vault": pin(vault),
        "iri": iri,
        "predicateObjectKeys": ["?p", "?o"],
        "returned": facts.get("returned", len(bindings)),
        "labels": labels,
        "sample": bindings[:6],
    }


def confirm_identity():
    found = {}
    for vault, reference in REFERENCES.items():
        for iri, expected in reference.items():
            row = vault_po(vault, iri)
            if expected.casefold() not in [label.strip('"').casefold() for label in row["labels"]]:
                raise SystemExit(f"vault identity failed for {iri}: {row['labels']}")
            found[iri] = row
    write_json(SOURCE / "ontology-confirmation.json", {"queries": list(found.values())})
    return found


def unique_q42_path():
    return Q42_UNIQUE


def prepare_overlay(ontology, overwrite=False):
    folder = SOURCE
    vibe = overlay_vibe()
    if vibe.count("hypermedia.manifold.seal_sdf_brick_10d") != len(NAMED_CAVITY_FRAGMENTS):
        raise SystemExit("each cavity requires a seal")
    for filename, build in {
        "source.vibe": lambda: vibe, "element.n3": overlay_n3, "element.shacl.ttl": overlay_shacl,
        "element.shex": overlay_shex, "partonomy-rules.n3": overlay_rules, "species.md": overlay_species,
        "manifest.q42.yaml": overlay_manifest, "authorship.n3": overlay_authorship, "rights/authorship.n3": overlay_authorship,
    }.items():
        write_text(folder / filename, build(), overwrite=overwrite)
    write_json(folder / "landmarks.json", {"units": "metre", "sectionPlanes": PLANES}, overwrite=overwrite)
    write_json(folder / "source-register.json", {"evidenceReceipt": "ontology-confirmation.json", "queriesVerified": len(ontology)}, overwrite=overwrite)
    q42 = folder / "element.q42"
    unique = unique_q42_path()
    if not unique.exists():
        native(folder, ["compile", "--source", folder / "element.n3", "--out", unique, "--format", "n3"], folder / f"{RUN}-compile.log")
    if not q42.exists():
        native(folder, ["compile", "--source", folder / "element.n3", "--out", q42, "--format", "n3"], folder / "element-compile.log")
    def triples(vault):
        result = native(folder, ["sparql", "--vault", vault, "--query",
                                 "SELECT ?s ?p ?o WHERE { ?s ?p ?o }", "--format", "json", "--limit", "1000"])
        bindings = json.loads(result.stdout)["bindings"]
        return sorted(json.dumps(row, sort_keys=True) for row in bindings)
    if triples(q42) != triples(unique):
        raise SystemExit("canonical element vaults differ in SPARQL results")
    return folder

def section_metrics(run, name):
    path = EXPORT / "sections" / f"{name}.json"
    if not path.exists():
        path = EXPORT / "dist" / "sections" / f"{name}.json"
    if not path.exists():
        return {"path": path.as_posix(), "missing": True, "wall_triangles": 0, "lumen_triangles": 0}
    doc = json.loads(path.read_text(encoding="utf-8"))
    wall = int(doc.get("wall_triangles") or doc.get("cut_wall_triangles") or 0)
    lumen = int(doc.get("lumen_triangles") or 0)
    return {
        "path": path.as_posix(),
        "wall_triangles": wall,
        "cut_wall_triangles": doc.get("cut_wall_triangles"),
        "lumen_triangles": lumen,
        "triangle_count": doc.get("triangle_count"),
        "schema": doc.get("schema"),
        "plane_abcd": doc.get("plane_abcd"),
        "pick_groups": [
            {"iri": g.get("iri"), "index_count": g.get("index_count"), "surface_region": g.get("surface_region")}
            for g in (doc.get("pick_groups") or [])
        ],
    }


def ten_d_fragments(path):
    data = Path(path).read_bytes()
    return [{"fragment": fragment, "present": (ASSET_IRI + fragment).encode("utf-8") in data} for fragment in NAMED_CAVITY_FRAGMENTS]


def pick_group_iris(run):
    iris = []
    section_dir = EXPORT / "sections"
    if not section_dir.exists():
        section_dir = EXPORT / "dist" / "sections"
    if not section_dir.exists():
        return iris
    for path in sorted(section_dir.glob("*.json")):
        doc = json.loads(path.read_text(encoding="utf-8"))
        for group in doc.get("pick_groups") or []:
            iri = group.get("iri")
            if iri:
                iris.append({"section": path.name, "iri": iri})
    return iris


def cavity_iri_gate(leaf, run):
    table = ten_d_fragments(leaf)
    missing = [row["fragment"] for row in table if not row["present"]]
    groups = pick_group_iris(run)
    group_iris = {row["iri"] for row in groups}
    child_hits = [fragment for fragment in NAMED_CAVITY_FRAGMENTS if any(fragment in iri for iri in group_iris)]
    correct = all({"section": name + ".json", "iri": iri} in groups for name, iri in CUT_IRIS.items())
    collapsed = (not child_hits) or (len(child_hits) < len(NAMED_CAVITY_FRAGMENTS))
    return {
        "primary10dFragments": table,
        "missingPrimaryFragments": missing,
        "pickGroups": groups,
        "pickGroupChildHits": child_hits,
        "collapsedOntoSingleLumen": collapsed,
        "pass": correct and not missing and not collapsed and len(child_hits) == len(NAMED_CAVITY_FRAGMENTS),
    }


def produce_overlay():
    heartbeat()
    folder = package_dir()
    hmc = BUNDLE
    export = EXPORT
    present = BUNDLE.with_suffix(".html")
    leaf = export / f"{SLUG}.10d"
    field = export / f"{SLUG}.sdfb"
    if leaf.exists() and field.exists() and hmc.exists():
        return identity_from_10d(leaf), leaf, field, hmc
    if hmc.exists() or export.exists() or present.exists():
        raise SystemExit(f"create-only refuse {hmc} or {export} or {present}")
    args = [
        "produce",
        "--profile",
        "files",
        "--quality-profile",
        "production16",
        "--source",
        SOURCE / "source.vibe",
    ]
    for filename, kind, key in OVERLAY_INPUTS:
        args.extend(["--input", key, kind, SOURCE / filename])
    native(
        folder,
        [*args, "--out", hmc, "--export-dir", export, "--present", present],
        folder / f"{RUN}-produce.log",
        timeout=3600,
        gpu=True,
    )
    if not leaf.exists():
        raise SystemExit(f"produce did not write {leaf}")
    return identity_from_10d(leaf), leaf, field, hmc


def reopen_overlay():
    heartbeat()
    folder = package_dir()
    hmc = BUNDLE
    strict = STRICT
    strict.parent.mkdir(parents=True, exist_ok=True)
    export = STRICT.parent / "export"
    present = STRICT.with_suffix(".html")
    if not strict.exists():
        if export.exists() or present.exists():
            raise SystemExit(f"create-only refuse {strict} or {export} or {present}")
        native(
            folder,
            ["produce", "--reopen", hmc, "--out", strict, "--export-dir", export, "--present", present],
            folder / f"{RUN}-reopen.log",
            timeout=1800,
            gpu=True,
        )
    return sha(hmc) == sha(strict), strict


def preview_overlay():
    heartbeat()
    folder = package_dir()
    out = PREVIEW
    leaf = EXPORT / f"{SLUG}.10d"
    if out.exists():
        return out
    native(
        folder,
        [
            "preview",
            "--asset",
            leaf,
            "--out",
            out,
            "--hmc",
            BUNDLE,
            "--asset-key",
            f"outputs/{SLUG}.10d",
        ],
        folder / f"{RUN}-preview.log",
        timeout=900,
        gpu=True,
    )
    return out


def verify_overlay():
    folder = package_dir()
    log = folder / f"{RUN}-verify.log"
    native(folder, ["verify-outputs", EXPORT], log, timeout=180, check=False)
    return log


def validate_overlay(leaf):
    folder = package_dir()
    log = folder / f"{RUN}-validate.log"
    native(
        folder,
        ["validate-model", "--class", "HumanAnatomy", "--asset", leaf],
        log,
        timeout=180,
        check=False,
    )
    return log


def write_handoff(meta, leaf, field, hmc, match, strict, preview, verify_log, cuts, receipt, cavity_gate):
    pngs = {name: pin(preview / filename) for name, filename in {
        "front": "front-view-assumed.png", "side": "side-view-assumed.png",
        "threeQuarter": "three-quarter-view-assumed.png",
    }.items()}
    for name, metrics in cuts.items():
        source_name = "microvascular-unrigged.10d" if CUT_IRIS[name] == LUMEN else "postcapillary-venular-lumen.10d"
        metrics["sourceMember"] = pin(EXPORT / source_name)
        cut_doc = json.loads(Path(metrics["path"]).read_text(encoding="utf-8"))
        if cut_doc.get("source_sha256") != metrics["sourceMember"]["sha256"]:
            raise SystemExit(f"{name} cut source digest does not match its retained HMC member")
        metrics.update(pin(metrics["path"]))
    handoff = {
        "schema": "qualia.anatomy.producer-handoff/v1", "wave": 60, "job": JOB, "jobIds": [JOB],
        "slug": SLUG, "assetId": ASSET_IRI, "windowsFolder": HERE.name, "packageRoot": HERE.as_posix(),
        "candidateRun": RUN, "sourceRoot": SOURCE.as_posix(), "nativeAuthoring": "rework", "status": "engineering-candidate",
        "producer": "w60-p8-myocardial-capillary-bed",
        "candidateAssets": [{"slug": SLUG, "assetId": ASSET_IRI, "candidateRun": RUN, "role": "candidate"}],
        "synth": pin(SYNTH), "authorScript": pin(Path(__file__)),
        "package": {
            "overlayHmc": pin(hmc), "overlay10d": {**pin(leaf), **meta, "memberKey": f"outputs/{SLUG}.10d"},
            "overlaySdfb": pin(field), "overlayQ42": pin(SOURCE / "element.q42"),
            "overlayQ42Unique": pin(unique_q42_path()), "canonicalQ42Member": f"outputs/semantics/{SLUG}.q42", "overlayVibe": pin(SOURCE / "source.vibe"),
            "strictReopen": {**pin(strict), "match": match}, "previews": pngs,
            "primaryCutSource10d": pin(EXPORT / "microvascular-unrigged.10d"),
            "secondary10d": pin(EXPORT / "postcapillary-venular-lumen.10d"),
            "secondarySdfb": pin(EXPORT / "postcapillary-venular-lumen.sdfb"),
            "verifyOutputs": pin(verify_log), "validateModel": pin(HERE / f"{RUN}-validate.log"),
            "ontologyConfirmation": pin(SOURCE / "ontology-confirmation.json"),
        },
        "inspect10d": meta, "reopenMatch": match, "cutaways": cuts, "cavityIriGate": cavity_gate,
        "nativePreview": {"receipt": receipt, "dir": preview.as_posix()},
        "rights": RIGHTS,
    }
    files = [entry for entry in handoff["package"].values() if isinstance(entry, dict) and "path" in entry]
    files.extend(pngs.values())
    files.extend({key: cut[key] for key in ("path", "sha256", "bytes")} for cut in cuts.values())
    files.extend(pin(SOURCE / filename) for filename, _, _ in OVERLAY_INPUTS)
    files.append(handoff["authorScript"])
    files.append(pin(BUNDLE.with_suffix(".html")))
    handoff["artifacts"] = files
    handoff["semanticScope"] = {
        "longitudinal-anastomosis": "The rolled longitudinal section exposes the feeding split and paths and leaves the collector out of plane.",
        "transverse-microbed": "The centre plane intersects the separated loop paths under the shared arteriolar-capillary binding.",
        "oblique-capillary-plexus": "The oblique terminal plane intersects the widened collecting junction under the postcapillary venular binding.",
        "continuousLumen": "Both seals encode the same connected wall with different per-cut bindings, corresponding to separate named regions of one communicating lumen.",
        "teachingScale": "400× enlargement with rendered coordinates multiplied by 0.0025 for illustrative physical-scale coordinates.",
    }
    write_json(HERE / HANDOFF_NAME, handoff)
    return handoff


def main():
    pin(SYNTH, SYNTH_SHA)
    prepare_overlay(confirm_identity())
    meta, leaf, field, hmc = produce_overlay()
    if not all(meta[key] for key in ("has_sdfb", "has_holo", "has_cbld", "has_skl2", "inline_mesh")) or meta["has_aref"]:
        raise SystemExit(f"required primary sections failed: {meta}")
    if meta["mesh_triangle_count"] < MIN_TRIANGLES:
        raise SystemExit(f"mesh triangle gate failed: {meta}")
    components = meta["closedComponents"]
    if (
        len(components) != 2
        or [c["eulerCharacteristic"] for c in components] != [0, 0]
        or any(c["nonTwoSidedEdges"] for c in components)
        or components[0]["signedVolume6Quantized"] * components[1]["signedVolume6Quantized"] >= 0
    ):
        raise SystemExit(f"closed shell and single communicating lumen gate failed: {components}")
    if not meta["patencySample"]["pass"]:
        raise SystemExit(f"inline mesh patency sample failed: {meta}")
    if sha(leaf) != sha(HERE / "native-g" / "card-micro-capillary-r2.10d"):
        raise SystemExit("canonical inline 10D differs from approved native-g geometry")
    if sha(field) != sha(HERE / "native-g" / "card-micro-capillary-r2.sdfb"):
        raise SystemExit("canonical SDFB differs from approved native-g field")
    preview = preview_overlay()
    cuts = {name: section_metrics(RUN, name) for name in PLANES}
    for name, metrics in cuts.items():
        if metrics["wall_triangles"] < MIN_WALL or metrics["lumen_triangles"] < MIN_LUMEN:
            raise SystemExit(f"cutaway triangle gate failed: {name} {metrics}")
    cavity = cavity_iri_gate(leaf, RUN)
    if not all(meta["cavityIris"].values()):
        raise SystemExit(f"SKL2 cavity string table failed: {meta}")
    if not cavity["pass"]:
        raise SystemExit(f"cavity IRI gate failed: {cavity}")
    match, strict = reopen_overlay()
    if not match:
        raise SystemExit("strict reopen SHA mismatch")
    verify_log = verify_overlay()
    validate_overlay(leaf)
    receipt = json.loads((preview / "review-receipt.json").read_text(encoding="utf-8"))
    write_handoff(meta, leaf, field, hmc, match, strict, preview, verify_log, cuts, receipt, cavity)
    print(HANDOFF_NAME)


if __name__ == "__main__":
    main()





















