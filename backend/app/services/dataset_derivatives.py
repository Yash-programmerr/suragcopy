"""Windowed, versioned quality masks and six-band-derived spectral indices."""
from contextlib import ExitStack
import numpy as np
import rasterio
from rasterio.shutil import copy as raster_copy
from app.core.storage import resolve_storage_path, storage_root
from app.services.dataset_utils import digest_file
from app.services.raster import ALL_BANDS, BANDS


def derivatives(paths, target):
    output = {}
    with ExitStack() as stack:
        inputs = {b: stack.enter_context(rasterio.open(resolve_storage_path(paths[b]))) for b in ALL_BANDS}
        profile = inputs['B02'].profile.copy()
        sinks = {}
        for name in ('VALID', 'CLEAR', 'NDVI', 'NDWI', 'NDBI'):
            mask = name in {'VALID', 'CLEAR'}
            metadata = profile | {'dtype': 'uint8' if mask else 'float32', 'nodata': 255 if mask else -9999}
            sinks[name] = stack.enter_context(rasterio.open(target / f'{name}.working.tif', 'w', **metadata))
        for _, window in inputs['B02'].block_windows(1):
            values = {b: src.read(1, window=window, masked=True).astype('float32').filled(np.nan) for b, src in inputs.items()}
            valid = np.logical_and.reduce([np.isfinite(values[b]) for b in BANDS])
            clear = valid & np.isin(values['SCL'], [4, 5, 6])
            sinks['VALID'].write(valid.astype('uint8'), 1, window=window)
            sinks['CLEAR'].write(clear.astype('uint8'), 1, window=window)
            for name, a, b in [('NDVI', 'B08', 'B04'), ('NDWI', 'B03', 'B08'), ('NDBI', 'B11', 'B08')]:
                denominator = values[a] + values[b]
                index = np.full(valid.shape, -9999, dtype='float32')
                np.divide(values[a] - values[b], denominator, out=index, where=clear & (np.abs(denominator) > 1e-8))
                sinks[name].write(index, 1, window=window)
    for name in sinks:
        temporary, final = target / f'{name}.working.tif', target / f'{name}.tif'
        raster_copy(temporary, final, driver='COG', compress='DEFLATE', overview_resampling='nearest' if name in {'VALID', 'CLEAR'} else 'average')
        temporary.unlink()
        output[name] = {'path': final.relative_to(storage_root()).as_posix(), 'sha256': digest_file(final), 'version': 'surag-s2-v2', 'role': 'quality' if name in {'VALID', 'CLEAR'} else 'index'}
    return output
