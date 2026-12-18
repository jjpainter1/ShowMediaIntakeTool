export const PATTERN_FONT_FAMILY = '"SMIT Inter", Inter, sans-serif';

let loadPromise: Promise<boolean> | null = null;

export function loadPatternFonts(): Promise<boolean> {
  if (loadPromise !== null) {
    return loadPromise;
  }

  loadPromise = (async (): Promise<boolean> => {
    try {
      // Check if FontFace is available
      if (typeof FontFace === 'undefined') {
        return false;
      }

      // Determine the correct context for fonts
      const fontContext =
        typeof document !== 'undefined' && document.fonts
          ? document.fonts
          : typeof self !== 'undefined' && 'fonts' in self
            ? (self as unknown as { fonts: FontFaceSet }).fonts
            : null;

      if (!fontContext) {
        return false;
      }

      // Construct the font URL
      const url = new URL('./assets/Inter-VariableFont_opsz,wght.ttf', import.meta.url).href;

      // Create and load the font face
      const face = new FontFace('SMIT Inter', `url(${url})`, {
        weight: '100 900',
        style: 'normal',
      });

      await face.load();
      fontContext.add(face);

      return true;
    } catch {
      // Silently handle errors (e.g., headless environments, network issues)
      return false;
    }
  })();

  return loadPromise;
}
