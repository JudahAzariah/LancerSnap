/**
 * LS-31: a picked photo is redrawn as a new JPEG before upload, so the
 * original file (and its metadata, including location) never leaves the device.
 */
import { ImageManipulator, SaveFormat } from 'expo-image-manipulator';

import { cleanPhoto, MAX_PHOTO_EDGE, PHOTO_QUALITY } from '@/report/cleanPhoto';

jest.mock('expo-image-manipulator', () => ({
  SaveFormat: { JPEG: 'jpeg', PNG: 'png', WEBP: 'webp' },
  ImageManipulator: { manipulate: jest.fn() },
}));

const resize = jest.fn();
const saveAsync = jest.fn();

beforeEach(() => {
  jest.clearAllMocks();
  const context = {
    resize: resize.mockImplementation(() => context),
    renderAsync: jest.fn(async () => ({ saveAsync })),
  };
  jest.mocked(ImageManipulator.manipulate).mockReturnValue(context as never);
  saveAsync.mockResolvedValue({ uri: 'file:///cache/clean.jpg', width: 2048, height: 1536 });
});

it('saves a new JPEG instead of uploading the original file', async () => {
  const result = await cleanPhoto({
    uri: 'file:///photos/original.heic',
    width: 1200,
    height: 900,
  });
  expect(ImageManipulator.manipulate).toHaveBeenCalledWith('file:///photos/original.heic');
  expect(saveAsync).toHaveBeenCalledWith({ format: SaveFormat.JPEG, compress: PHOTO_QUALITY });
  expect(result.uri).toBe('file:///cache/clean.jpg');
});

it('keeps a photo that is already small at its size', async () => {
  await cleanPhoto({ uri: 'file:///a.jpg', width: 1200, height: 900 });
  expect(resize).not.toHaveBeenCalled();
});

it.each([
  [5712, 4284, { width: MAX_PHOTO_EDGE }],
  [4284, 5712, { height: MAX_PHOTO_EDGE }],
])('scales a %ix%i photo down on its longest side', async (width, height, expected) => {
  await cleanPhoto({ uri: 'file:///big.jpg', width, height });
  expect(resize).toHaveBeenCalledWith(expected);
});
