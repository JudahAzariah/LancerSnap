/**
 * Re-encode a picked photo before it leaves the device (LS-31; privacy).
 *
 * The photo is redrawn from its pixels and saved as a new JPEG, so the
 * camera's metadata (including where the photo was taken) is not carried
 * over, and HEIC photos become JPEG. Large photos are scaled down to
 * MAX_PHOTO_EDGE on their longest side, which keeps uploads quick and is
 * still more detail than staff or the AI analysis use.
 *
 * The backend cleans every photo again at submission and is the authority:
 * this step only means the original file is never uploaded.
 */
import { ImageManipulator, SaveFormat } from 'expo-image-manipulator';

export const MAX_PHOTO_EDGE = 2048;
export const PHOTO_QUALITY = 0.85;

export type CleanedPhoto = { uri: string; width: number; height: number };

export async function cleanPhoto(photo: {
  uri: string;
  width: number;
  height: number;
}): Promise<CleanedPhoto> {
  const context = ImageManipulator.manipulate(photo.uri);
  if (Math.max(photo.width, photo.height) > MAX_PHOTO_EDGE) {
    context.resize(
      photo.width >= photo.height ? { width: MAX_PHOTO_EDGE } : { height: MAX_PHOTO_EDGE },
    );
  }
  const image = await context.renderAsync();
  const saved = await image.saveAsync({ format: SaveFormat.JPEG, compress: PHOTO_QUALITY });
  return { uri: saved.uri, width: saved.width, height: saved.height };
}
