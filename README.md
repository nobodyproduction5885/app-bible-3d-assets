# Bible 3D Assets

**Fun project · Creative sandbox** · Source under review

Build synthetic objects and study reconstructions with Python recipes and Blender scripts.

[Current scope](docs/STATUS.md) · [Security](SECURITY.md) · [Contributing](CONTRIBUTING.md)

## Inspect the vessel offline

From a clean checkout with Python 3.11 or later, run the following commands at the repository root. The reviewer prints a temporary loopback URL. Open it locally to select the three parts and export feedback. Stop the server after review.

```sh
python -B -m bible3d validate --run examples/review-fixture
python -B -m bible3d review --run examples/review-fixture
```

The fixture is synthetic. Blender is only necessary for real production. The included browser files are compiled from the TypeScript source. The [evaluation catalog](catalog/asset-catalog.json) contains one unreviewed candidate and 68 demonstration exercises. No source corpus or network connection is needed.

## Try a small example

Start with [`examples/review-fixture/inputs/recipe.json`](examples/review-fixture/inputs/recipe.json).

Compare the example recipe and its exported parts. Record the Blender version and inspect the mesh before using a reconstructed object in a historical scene.

## Scope and data

Begin with the synthetic vessel. The altar is an unreviewed reconstruction. Rendering requires a separate Blender installation.

Use fictional inputs in a separate workspace. Keep credentials, personal data, exports and backups outside the checkout.

## Check the source

Use a dedicated Python environment that meets the [project requirements](pyproject.toml). Start in a clean checkout at the repository root.

```sh
python -B -m bible3d --help
python -B -m bible3d catalog validate
python -B -m bible3d self-test
```

Python 3.11 or later can inspect the CLI without rendering. Install Blender separately to render assets.

These checks cover selected components. See [validation boundaries](docs/STATUS.md) before using the results to assess a release.

## License

[Source-available evaluation](LICENSE.md) applies to the original project material. Third-party components retain their own terms.
