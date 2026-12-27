
import bpy
import argparse
import sys
import math

from pathlib import Path
from mathutils import Vector


# --------------------------------------------------
# Configuration
# --------------------------------------------------

RESOLUTION = 512
CAMERA_ANGLE = (30, 0, 35)  # Degrees: X, Y, Z
CAMERA_DISTANCE = 3.0
OBJECT_MARGIN = 1.25

LIGHT_ENERGY = 1000
LIGHT_SIZE = 4.0


# --------------------------------------------------
# Arguments
# --------------------------------------------------

def get_arguments():
    argv = sys.argv

    if "--" not in argv:
        raise RuntimeError(
            "Expected --input and --output arguments"
        )

    parser = argparse.ArgumentParser()

    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)

    return parser.parse_args(argv[argv.index("--") + 1:])


# --------------------------------------------------
# Scene setup
# --------------------------------------------------

def clear_scene():
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)

    for material in bpy.data.materials:
        bpy.data.materials.remove(material)


def setup_scene():
    scene = bpy.context.scene

    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = RESOLUTION
    scene.render.resolution_y = RESOLUTION
    scene.render.resolution_percentage = 100

    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.film_transparent = True

    # Neutral colour management
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"

    return scene


# --------------------------------------------------
# Texture
# --------------------------------------------------

def apply_texture(obj, texture_path):
    image = bpy.data.images.load(
        str(texture_path),
        check_existing=True
    )

    material = bpy.data.materials.new(
        name=f"{obj.name}_Material"
    )

    material.use_nodes = True

    nodes = material.node_tree.nodes
    links = material.node_tree.links

    bsdf = nodes.get("Principled BSDF")

    texture = nodes.new("ShaderNodeTexImage")
    texture.image = image

    links.new(
        texture.outputs["Color"],
        bsdf.inputs["Base Color"]
    )

    # Preserve texture alpha if present
    links.new(
        texture.outputs["Alpha"],
        bsdf.inputs["Alpha"]
    )

    obj.data.materials.clear()
    obj.data.materials.append(material)


# --------------------------------------------------
# Camera and lighting
# --------------------------------------------------

def setup_camera(scene, center, size):

    direction = Vector(CAMERA_ANGLE)

    # Convert angles into a direction vector
    direction = Vector((
        math.cos(math.radians(CAMERA_ANGLE[0]))
        * math.cos(math.radians(CAMERA_ANGLE[2])),

        math.cos(math.radians(CAMERA_ANGLE[0]))
        * math.sin(math.radians(CAMERA_ANGLE[2])),

        math.sin(math.radians(CAMERA_ANGLE[0]))
    ))

    direction.normalize()

    bpy.ops.object.camera_add(
        location=center + direction * size * CAMERA_DISTANCE
    )

    camera = bpy.context.object
    camera.data.type = "ORTHO"
    camera.data.ortho_scale = size * OBJECT_MARGIN

    camera.rotation_euler = (
        center - camera.location
    ).to_track_quat("-Z", "Y").to_euler()

    scene.camera = camera

    # Lighting
    bpy.ops.object.light_add(
        type="SUN",
        location=center + Vector((size, -size, size * 2))
    )

    light = bpy.context.object
    light.data.energy    = 5
    light.data.exposure  = 1
    light.data.angle     = 3

    # Camera viewing direction (from object towards camera)
    camera_direction = (camera.location - center).normalized()

    # Camera's horizontal right direction
    camera_right = camera.matrix_world.to_3x3() @ Vector((1, 0, 0))

    # Rotate light direction 30 degrees to the side
    angle = math.radians(30)

    light_direction = (
        camera_direction * math.cos(angle)
        + camera_right * math.sin(angle)
    ).normalized()

    # Sun points in the opposite direction of incoming light
    light.rotation_euler = (
        -light_direction
    ).to_track_quat("-Z", "Y").to_euler()


# --------------------------------------------------
# Model rendering
# --------------------------------------------------

def render_model(obj_path, texture_path, output_path):

    print(f"Rendering: {obj_path.name}")

    clear_scene()

    scene = bpy.context.scene

    # Import OBJ
    bpy.ops.wm.obj_import(filepath=str(obj_path))

    objects = [
        obj for obj in scene.objects
        if obj.type == "MESH"
    ]

    if not objects:
        print(f"WARNING: No mesh found in {obj_path}")
        return

    # Apply texture to all mesh objects
    for obj in objects:
        apply_texture(obj, texture_path)

    # Calculate bounding box
    bpy.context.view_layer.update()

    corners = [
        obj.matrix_world @ Vector(corner)
        for obj in objects
        for corner in obj.bound_box
    ]

    minimum = Vector(map(min, zip(*corners)))
    maximum = Vector(map(max, zip(*corners)))

    center = (minimum + maximum) / 2
    size = (maximum - minimum).length

    # Avoid zero-sized models
    size = max(size, 0.001)

    setup_camera(scene, center, size)

    # Render
    scene.render.filepath = str(output_path)

    bpy.ops.render.render(write_still=True)

    print(f"Saved: {output_path}")


# --------------------------------------------------
# Main
# --------------------------------------------------

def main():

    args = get_arguments()

    input_dir = Path(args.input).resolve()
    output_dir = Path(args.output).resolve()

    output_dir.mkdir(parents=True, exist_ok=True)

    setup_scene()

    obj_files = sorted(input_dir.glob("*.obj"))

    print(f"Found {len(obj_files)} OBJ files")

    for obj_path in obj_files:

        texture_path = obj_path.with_suffix(".png")

        if not texture_path.exists():
            print(f"SKIPPING: Missing texture for {obj_path.name}")
            continue

        output_path = output_dir / obj_path.with_suffix(".png").name

        try:
            render_model(
                obj_path,
                texture_path,
                output_path
            )

        except Exception as error:
            print(f"ERROR: {obj_path.name}: {error}")

    print("Rendering complete!")


if __name__ == "__main__":
    main()
