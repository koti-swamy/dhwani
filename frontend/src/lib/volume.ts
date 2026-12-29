/** 1 for no change, less for songs that are louder than the rest. Never louder than the original. */
export const evenFactor = (gainDb?: number | null): number => (gainDb && gainDb < 0 ? 10 ** (gainDb / 20) : 1);
