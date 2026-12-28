# Bible 3D Assets · Current scope

Build synthetic objects and study reconstructions with Python recipes and Blender scripts.

Begin with the synthetic vessel. The altar is an unreviewed reconstruction. Rendering requires a separate Blender installation.

## Validation boundaries

Start with the [source instructions](../README.md) and the [example or implementation](../examples/review-fixture/inputs/recipe.json). Compare the observed result with the expected behavior before relying on it.

Python 3.11 or later can inspect the CLI without rendering. Install Blender separately to render assets.

Run `python scripts/check-public-source.py` with Python 3.10 or later for an offline link and inventory check. It does not install dependencies, start a service or validate application behavior.

## Roadmap and limits

The status labels below come from source or project notes. A TODO records an idea without a delivery date or commitment.

- **Unreviewed** · The altar reconstruction still needs independent historical and visual review. [Source](../LICENSE.md)

## Test references

- [`tests/test_altar_c_diagnostics.py`](../tests/test_altar_c_diagnostics.py)
- [`tests/test_altar_diagnostics.py`](../tests/test_altar_diagnostics.py)
- [`tests/test_altar_height_comparison.py`](../tests/test_altar_height_comparison.py)

## Reporting results

Record the commit, operating system, tool versions, exact command and observed output. Distinguish source checks from interactive use, installation and release qualification. Mark checks that require unavailable inputs as unverified.
