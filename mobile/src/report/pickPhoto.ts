import * as ImagePicker from 'expo-image-picker';

import { cleanPhoto } from '@/report/cleanPhoto';
import { photoProblem, type ReportPhoto, resolveMimeType } from '@/report/photo';

export type PickResult =
  | { status: 'picked'; photo: ReportPhoto }
  | { status: 'cancelled' }
  /** The user has not allowed access; `message` says what to do about it. */
  | { status: 'denied'; message: string }
  /** The photo cannot be used, or the picker failed; `message` says why. */
  | { status: 'rejected'; message: string };

const PICKER_OPTIONS: ImagePicker.ImagePickerOptions = {
  // Photographs only: the report flow has no use for video.
  mediaTypes: ['images'],
  allowsMultipleSelection: false,
  quality: 0.8,
  // Photo metadata (which can include where the photo was taken) is not
  // requested. Location comes only from the campus location the student picks.
  exif: false,
};

const NOT_PREPARED = 'This photo could not be prepared. Take a new photo or choose a different one.';

async function toResult(result: ImagePicker.ImagePickerResult): Promise<PickResult> {
  if (result.canceled || result.assets.length === 0) {
    return { status: 'cancelled' };
  }
  const asset = result.assets[0];
  // Only the type of the original matters here: it is re-encoded (and scaled
  // down if large) below, so its file size is not what gets uploaded.
  const typeProblem = photoProblem({
    mimeType: resolveMimeType(asset.mimeType, asset.uri),
    fileSize: null,
  });
  if (typeProblem) return { status: 'rejected', message: typeProblem };

  // LS-31: redraw it as a new JPEG, so its metadata (including where it was
  // taken) never leaves the device. The backend cleans it again on submit.
  let cleaned;
  try {
    cleaned = await cleanPhoto(asset);
  } catch {
    return { status: 'rejected', message: NOT_PREPARED };
  }
  const photo: ReportPhoto = {
    uri: cleaned.uri,
    mimeType: 'image/jpeg',
    fileSize: null, // Measured when the photo is read for upload.
    width: cleaned.width,
    height: cleaned.height,
  };
  return { status: 'picked', photo };
}

/** Open the camera to take a new photo. Asks for camera access if needed. */
export async function takePhoto(): Promise<PickResult> {
  try {
    const permission = await ImagePicker.requestCameraPermissionsAsync();
    if (!permission.granted) {
      return {
        status: 'denied',
        message: permission.canAskAgain
          ? 'Camera access is needed to take a photo. Allow access and try again, or choose a photo from your library instead.'
          : 'Camera access is turned off for LancerSnap. Turn it on in your device settings, or choose a photo from your library instead.',
      };
    }
    return toResult(await ImagePicker.launchCameraAsync(PICKER_OPTIONS));
  } catch {
    return {
      status: 'rejected',
      message:
        'The camera could not be opened on this device. Choose a photo from your library instead.',
    };
  }
}

/** Open the system photo picker to choose an existing photo. */
export async function choosePhoto(): Promise<PickResult> {
  try {
    // The system picker needs no permission prompt: the app only receives the
    // one photo the user selects.
    return toResult(await ImagePicker.launchImageLibraryAsync(PICKER_OPTIONS));
  } catch {
    return { status: 'rejected', message: 'Your photo library could not be opened. Try again.' };
  }
}
