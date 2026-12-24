import json
import sys

import click

from pathlib import Path

from constants import GAME_IDS
from extract   import inspect_iso, is_rff, save_file, extract_file, extract_entries
from extract.objects import carve_textures, carve_models
from extract.rff_struct_constants import ObjectType, ObjectCategory

@click.group()
def manager():
    pass


@manager.group()
def extract():
    """Subcommand: Extract game files"""
    pass



@extract.command()
@click.argument('iso',      required=True)
@click.argument('location', required=True)
@click.option("-t", "--no-textures", is_flag=True)
def models(iso, location, no_textures=False):
    """Subcommand: Extract Models and Textures from the Rune Factory Frontier .iso"""
    assert_rff_iso(iso)
    click.echo("Extracting Models")
    total_models = 0
    _carve_textures = False
    for i, (info, data) in enumerate(extract_entries(iso)):
        category = info.category.value
        if _carve_textures:
            if info.type == ObjectType.TEXTURE:
                for index, texture in enumerate(carve_textures(data)):
                    if not texture.name:
                        texture.name = f"{Path(info.name).stem}_{index:0>3})"
                    file_location = Path(location) / category / Path(info.name).parent.name
                    file_location.mkdir(parents=True, exist_ok=True)
                    texture.save_image(file_location / texture.name)
            _carve_textures = False
            continue
        if info.type != ObjectType.MODEL:
            continue
        models = carve_models(data)
        for index, model in enumerate(models):
            if not model.name:
                model.name = f"{Path(info.name).stem}_{index:0>3})"
            file_location = Path(location) / category / Path(info.name).parent.name
            file_location.mkdir(parents=True, exist_ok=True)
            model.save_model(file_location / model.name)
        total_models += len(models)
        if not no_textures:
            # Next round, we carve the textures too, if they exist
            _carve_textures = True
    click.echo(f"{total_models} models extracted.")



@manager.command()
@click.argument('iso',      required=True)
@click.argument('location', required=True)
def unpack(iso, location):
    """Subcommand: Unpack .iso"""
    try:
        data = inspect_iso(iso)
        click.echo(f"\nUnpacking {data['game_title']} to {location}\n")
        with click.progressbar( data['files'] ) as bar:
            for file_path in bar:
                output_path = Path(location) / file_path
                save_file(iso, file_path, output_path)
    except Exception as e:
        click.echo("ERROR: Not a valid WII iso")



@manager.command()
@click.argument('iso', required=True)
@click.option("-j", "--as-json", is_flag=True)
@click.option("-f", "--is-runefactory-frontier", is_flag=True)
@click.option("-l", "--list-files", is_flag=True)
def inspect(iso, as_json, is_runefactory_frontier, list_files):
    """Subcommand: Inspect .iso"""
    try:
        data = inspect_iso(iso)
        if is_runefactory_frontier:
            assert_rff_iso(iso)
            sys.exit()
        else:
            if as_json:
                if not list_files:
                    data['files'] = f"{len(data['files'])} files."
                click.echo(json.dumps(data, indent=2))
            else:
                click.echo(f"Game Title: {data['game_title']}")
                click.echo(f"Game ID:    {data['game_id'].decode()}")
                click.echo(f"Files:      {len(data['files'])} files")
    except Exception as e:
        print(e)
        click.echo("ERROR: Not a valid WII iso")





####
# Helper Functions


def assert_rff_iso(iso):
    try:
        data = inspect_iso(iso)
    except Exception as e:
        click.echo("ERROR: Not a valid WII iso")

    if is_rff(iso):
        language = GAME_IDS[data['game_id']][1]
        click.echo(f"Compatible game: Rune Factory Frontier ({language})")
    else:
        click.echo("Not a compatible iso")
        sys.exit(2)





if __name__ == '__main__':
    manager()
