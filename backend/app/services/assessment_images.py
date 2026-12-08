"""Strict raster-image validation and metadata-free model previews."""
import base64
import io
import re
import warnings
from pathlib import Path
from PIL import Image, ImageOps, UnidentifiedImageError

FORMATS={"PNG":("image/png",{'.png'}),"JPEG":("image/jpeg",{'.jpg','.jpeg'}),"WEBP":("image/webp",{'.webp'})}
MAX_BYTES=5*1024*1024
MAX_PIXELS=16000000

class ImageError(ValueError): pass

def validate(data,name):
    name=re.sub(r"[\x00-\x1f\x7f]","",(name or '').replace('\\','/').rsplit('/',1)[-1]).strip()
    if not name or len(name)>255:raise ImageError("Use a valid image filename")
    if not data or len(data)>MAX_BYTES:raise ImageError("Each image must be non-empty and at most 5 MB")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error',Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as image:
                fmt=image.format
                if fmt not in FORMATS or Path(name).suffix.lower() not in FORMATS[fmt][1]:raise ImageError("Use matching PNG, JPEG or WebP files")
                if image.width*image.height>MAX_PIXELS or max(image.size)>8000 or getattr(image,'n_frames',1)!=1:raise ImageError("Use one static image up to 16 megapixels and 8000 pixels per side")
                width,height=image.size;image.verify()
            with Image.open(io.BytesIO(data)) as image:image.load()
    except ImageError:raise
    except (UnidentifiedImageError,OSError,ValueError,Image.DecompressionBombError,Image.DecompressionBombWarning):raise ImageError("Image is malformed or exceeds safe limits") from None
    return ({'original_filename':name,'media_type':FORMATS[fmt][0],'size_bytes':len(data),'width':width,'height':height},data)

def preview(data):
    with Image.open(io.BytesIO(data)) as original:
        image=ImageOps.exif_transpose(original).convert('RGB');image.thumbnail((1800,1800))
        output=io.BytesIO();image.save(output,format='JPEG',quality=88)
    return 'data:image/jpeg;base64,'+base64.b64encode(output.getvalue()).decode('ascii')
