"""Wave 60 myocardial microvascular teaching volume, adapted from the Wave 59 enteric wall producer.
Copyright (c) 2026 Timothy Charles Holborn
CC BY-NC-ND 4.0 https://creativecommons.org/licenses/by-nc-nd/4.0/
"""

from datetime import datetime, timezone
from hashlib import sha256
from math import cos, pi, sin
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
SLUG = "card-micro-capillary-r2"
RUN = "native-d"
SOURCE = HERE / f"{RUN}-source"
Q42_UNIQUE = HERE.parents[1] / f"anatomy-wave60-{SLUG}-element-{RUN}.q42"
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
PLANES = {
    "transverse-microbed": [0.0, 1.0, 0.0, 0.0],
    "longitudinal-anastomosis": [0.0, 0.0, 1.0, 0.0],
    "oblique-capillary-plexus": [0.0, 0.958, 0.286761225, -0.02052],
}
CUT_IRIS = dict(zip(PLANES, (LUMEN, LUMEN, NEURAL)))
N_THETA = 40
MIN_TRIANGLES, MIN_WALL, MIN_LUMEN = 4500, 200, 350
HALF = 0.029

OVERLAY_INPUTS = (
    ("source.vibe", "vibe", "source.vibe"),
    ("source-register.json", "json", "source-register.json"),
    ("landmarks.json", "json", "landmarks.json"),
    ("element.n3", "n3", "element.n3"),
    ("element.q42", "q42", "element.q42"),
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


def envelope_ring(y):
    """Polar surface around the arterial trunk, rails and collecting venule."""
    u = y / HALF
    points = []
    for i in range(N_THETA):
        theta = 2.0*pi*i/N_THETA
        ridge = max(0.0, cos(2*theta + 0.34*sin(7*u)))**4
        fine = max(0.0, cos(6*theta - 3*u))**6
        flare = 0.67 + 0.33*max(0.0, 1.0 - (u/0.99)**4)
        flare *= 1.0 - 0.62 * max(0.0, (abs(u) - 0.86) / 0.14)**1.5
        rx = (0.007 + 0.004*(1.0-u*u) + 0.006*ridge + 0.0012*fine)*flare
        split_phase = min(1.0, max(0.0, (y + 0.019) / 0.033))
        midbed = sin(pi * split_phase)**2
        waist = 1.0 - 0.60*midbed*max(0.0, 1.0 - abs(cos(theta))/0.48)**1.5
        rz = (0.0053 + 0.0013*fine + 0.0015*cos(3*u)**2)*max(0.48, flare)*waist
        points.append((0.0013*sin(4.2*u) + rx*cos(theta), y, rz*sin(theta)))
    return points


def network_ring(y, lane):
    """Separate cutters intersect in the split and confluence, leaving one patent loop."""
    t = (y + 0.021) / 0.037
    midline = 0.0014*sin(4.2*y/HALF)
    if lane == "collector":
        x = midline + 0.0013*sin(6*y/HALF)
        z = 0.0009*sin(5.0*y/HALF)
        radius_x = 0.0028 + 0.0006*t
        radius_z = 0.00215
    else:
        sign = 1.0 if lane == "branch" else -1.0
        split = max(0.0, sin(pi * max(0.0, min(1.0, t))))**1.5
        x = midline + sign*(0.00045 + 0.0052*split)
        z = sign*0.00045 + 0.00065*sin(8.7*y/HALF + sign)
        radius_x = (0.0030 if lane == "trunk" else 0.00245) - 0.00065*split
        radius_z = 0.00245 - 0.00042*split
    return [
        (x + radius_x*cos(2*pi*i/N_THETA), y, z + radius_z*sin(2*pi*i/N_THETA))
        for i in range(N_THETA)
    ]


def network_stations(lo, hi, count):
    return tuple(lo + (hi-lo)*i/(count-1) for i in range(count))


def vibe_sections(rings):
    rows = []
    for ring_pts in rings:
        body = ",".join("[" + ",".join(fmt(axis) for axis in point) + "]" for point in ring_pts)
        rows.append("[" + body + "]")
    return ",\n".join(rows)


def loft_invoke(name, sections, interpolation="cubic"):
    return f"""let {name} = capability.invoke("hypermedia.manifold.loft", {{
    sections: [
{sections}
    ],
    interpolation: "{interpolation}",
    samples: 2,
    caps: true
}});"""


def difference_invoke(name, a, b):
    return f"""let {name} = capability.invoke("hypermedia.manifold.boolean_3d", {{
    a: {a}, b: {b}, op: "difference"
}});"""


def seal_invoke(name, lumen_iri):
    refinement = (
        [[-0.007, -0.020, -0.004], [0.005, -0.012, 0.004]]
        if lumen_iri == LUMEN else
        [[-0.004, 0.011, -0.004], [0.007, 0.023, 0.004]]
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

    def centre(y, lane):
        ring = network_ring(y, lane)
        x = (ring[0][0] + ring[N_THETA//2][0])/2
        z = (ring[0][2] + ring[N_THETA//2][2])/2
        return (x, y, z)

    def span(y, first, second, points):
        start = centre(y, first)
        end = centre(y, second)
        return [tuple(a + (b-a)*t/(points-1) for a, b in zip(start, end)) for t in range(points)]

    paths = {
        lane: [centre(y, lane) for y in network_stations(lo, hi, 151)]
        for lane, lo, hi in [
            ("trunk", -0.0238, 0.0176), ("branch", -0.0193, 0.0152), ("collector", 0.0128, 0.0233)
        ]
    }
    paths.update({
        "arteriolarSplit": span(-0.0181, "trunk", "branch", 41),
        "capillaryReunion": span(0.0138, "trunk", "branch", 41),
        "venularConnection": span(0.0142, "branch", "collector", 41),
    })
    barriers = [span(y, "trunk", "branch", 3)[1] for y in network_stations(-0.0102, 0.0052, 21)]
    metrics = {
        label: {"samples": len(points), "wallHits": sum(wall_at(point) for point in points)}
        for label, points in paths.items()
    }
    wall_samples = sum(wall_at(point) for point in barriers)
    # The two paths must remain distinct between their independently open junctions.
    return {"routes": metrics, "interveningWallSamples": wall_samples, "requiredWallSamples": len(barriers),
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
    blocks = [
        f"// {COPYRIGHT}\n// {LICENSE} {LICENSE_IRI}",
        'requires [capability("capability.invoke")];',
        loft_invoke("envelope", vibe_sections(envelope_ring(y) for y in stations(HALF, 25))),
        loft_invoke("trunk_cutter", vibe_sections(network_ring(y, "trunk") for y in network_stations(-0.024, 0.0178, 15))),
        loft_invoke("branch_cutter", vibe_sections(network_ring(y, "branch") for y in network_stations(-0.0195, 0.0154, 15))),
        loft_invoke("collector_cutter", vibe_sections(network_ring(y, "collector") for y in network_stations(0.0126, 0.0235, 9))),
        difference_invoke("after_trunk", "envelope", "trunk_cutter"),
        difference_invoke("after_branch", "after_trunk", "branch_cutter"),
        difference_invoke("wall_mesh", "after_branch", "collector_cutter"),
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
The two named regions are separately pickable. The branch and trunk cutters overlap
at split and confluence and the collector overlaps the confluence. The teaching volume
uses a reversible enlargement of 400×. Divide each rendered coordinate by 400 for the
schematic physical-scale coordinate. The trunk diameter at the inlet station is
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
  semantics: semantics/element.q42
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
        with q42.open("xb") as out:
            out.write(unique.read_bytes())
    if sha(q42) != sha(unique):
        raise SystemExit("unique element Q42 disagrees with retained element Q42")
    return folder

def section_metrics(run, name):
    path = package_dir() / run / "sections" / f"{name}.json"
    if not path.exists():
        path = package_dir() / run / "dist" / "sections" / f"{name}.json"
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
    section_dir = package_dir() / run / "sections"
    if not section_dir.exists():
        section_dir = package_dir() / run / "dist" / "sections"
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
    hmc = folder / f"{RUN}.hmc"
    export = folder / RUN
    present = folder / f"{RUN}.html"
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
    hmc = folder / f"{RUN}.hmc"
    strict = folder / f"{RUN}-strict.hmc"
    export = folder / f"{RUN}-strict"
    present = folder / f"{RUN}-strict.html"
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
    out = folder / f"{RUN}-preview"
    leaf = folder / RUN / f"{SLUG}.10d"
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
            folder / f"{RUN}.hmc",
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
    native(folder, ["verify-outputs", folder / RUN], log, timeout=180, check=False)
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
        metrics["sourceMember"] = pin(HERE / RUN / source_name)
        cut_doc = json.loads(Path(metrics["path"]).read_text(encoding="utf-8"))
        if cut_doc.get("source_sha256") != metrics["sourceMember"]["sha256"]:
            raise SystemExit(f"{name} cut source digest does not match its retained HMC member")
        metrics.update(pin(metrics["path"]))
    handoff = {
        "schema": "qualia.anatomy.producer-handoff/v1", "wave": 60, "job": JOB, "jobIds": [JOB],
        "slug": SLUG, "assetId": ASSET_IRI, "windowsFolder": SLUG, "packageRoot": HERE.as_posix(),
        "candidateRun": RUN, "sourceRoot": SOURCE.as_posix(), "nativeAuthoring": "rework", "status": "engineering-candidate",
        "producer": "w60-p8-myocardial-capillary-bed",
        "candidateAssets": [{"slug": SLUG, "assetId": ASSET_IRI, "candidateRun": RUN, "role": "candidate"}],
        "synth": pin(SYNTH), "authorScript": pin(Path(__file__)),
        "package": {
            "overlayHmc": pin(hmc), "overlay10d": {**pin(leaf), **meta, "memberKey": f"outputs/{SLUG}.10d"},
            "overlaySdfb": pin(field), "overlayQ42": pin(SOURCE / "element.q42"),
            "overlayQ42Unique": pin(unique_q42_path()), "overlayVibe": pin(SOURCE / "source.vibe"),
            "strictReopen": {**pin(strict), "match": match}, "previews": pngs,
            "primaryCutSource10d": pin(HERE / RUN / "microvascular-unrigged.10d"),
            "secondary10d": pin(HERE / RUN / "postcapillary-venular-lumen.10d"),
            "secondarySdfb": pin(HERE / RUN / "postcapillary-venular-lumen.sdfb"),
            "verifyOutputs": pin(verify_log), "validateModel": pin(HERE / f"{RUN}-validate.log"),
            "ontologyConfirmation": pin(SOURCE / "ontology-confirmation.json"),
        },
        "inspect10d": meta, "reopenMatch": match, "cutaways": cuts, "cavityIriGate": cavity_gate,
        "nativePreview": {"receipt": receipt, "dir": preview.as_posix()},
        "rights": RIGHTS,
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
    if not meta["patencySample"]["pass"]:
        raise SystemExit(f"inline mesh patency sample failed: {meta}")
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











