import "@testing-library/jest-dom/vitest";

// jsdom lacks matchMedia (used by ColorModeProvider).
if (typeof window !== "undefined" && !window.matchMedia) {
  window.matchMedia = (query: string) =>
    ({
      matches: false,
      media: query,
      onchange: null,
      addEventListener: () => {},
      removeEventListener: () => {},
      addListener: () => {},
      removeListener: () => {},
      dispatchEvent: () => false,
    }) as MediaQueryList;
}

// jsdom never loads images, so Radix AvatarImage would never render its <img>.
// Make every Image report a successful load.
if (typeof window !== "undefined") {
  class LoadedImage extends EventTarget {
    referrerPolicy = "";
    crossOrigin: string | null = null;
    complete = false;
    naturalWidth = 0;
    private _src = "";
    get src() {
      return this._src;
    }
    set src(value: string) {
      this._src = value;
      queueMicrotask(() => {
        this.complete = true;
        this.naturalWidth = 1;
        this.dispatchEvent(new Event("load"));
      });
    }
  }
  window.Image = LoadedImage as unknown as typeof Image;
}


