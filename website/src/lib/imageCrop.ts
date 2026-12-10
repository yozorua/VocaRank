// Image upload helpers for the crop dialogs (avatars, playlist covers, official live covers).
import type { Area } from 'react-easy-crop';

export const COVER_IMAGE_TYPES = ['image/jpeg', 'image/png', 'image/webp'];
export const MAX_IMAGE_BYTES = 5 * 1024 * 1024;   // the API's limit (api/images.py)

export const readFileAsDataURL = (file: File): Promise<string> =>
    new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(reader.result as string);
        reader.onerror = () => reject(reader.error);
        reader.readAsDataURL(file);
    });

/** Redraws the image on a canvas to bake in its EXIF orientation, so the cropper works on upright pixels. */
export const normalizeOrientation = (dataUrl: string): Promise<string> =>
    new Promise((resolve, reject) => {
        const img = new window.Image();
        img.onload = () => {
            const canvas = document.createElement('canvas');
            // After the browser applies EXIF, img.width/height are the displayed dimensions.
            canvas.width = img.width;
            canvas.height = img.height;
            const ctx = canvas.getContext('2d');
            if (!ctx) { resolve(dataUrl); return; }
            ctx.drawImage(img, 0, 0, img.width, img.height);
            resolve(canvas.toDataURL('image/jpeg', 0.95));
        };
        img.onerror = () => reject(new Error('Image load failed'));
        img.src = dataUrl;
    });

/** The cropped area scaled to width × height, as a JPEG. */
export const cropImage = (src: string, area: Area, width: number, height: number): Promise<Blob | null> =>
    new Promise((resolve, reject) => {
        const image = new window.Image();
        image.onload = () => {
            const canvas = document.createElement('canvas');
            canvas.width = width;
            canvas.height = height;
            const ctx = canvas.getContext('2d');
            if (!ctx) { resolve(null); return; }
            ctx.drawImage(image, area.x, area.y, area.width, area.height, 0, 0, width, height);
            canvas.toBlob(blob => { if (blob) resolve(blob); else reject(new Error('Canvas is empty')); }, 'image/jpeg', 0.95);
        };
        image.onerror = () => reject(new Error('Image load failed'));
        image.src = src;
    });
