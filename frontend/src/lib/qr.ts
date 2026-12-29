// A small QR code maker for short addresses: bytes, error correction L, sizes 1 to 5 (up to 106 letters).

/** For each size: how many bytes carry data, and how many correct errors */
const SIZES = [[19, 7], [34, 10], [55, 15], [80, 20], [108, 26]];

const EXP: number[] = [];
const LOG: number[] = [];
for (let i = 0, x = 1; i < 255; i++) {
  EXP[i] = x;
  LOG[x] = i;
  x = x & 128 ? (x << 1) ^ 0x11d : x << 1;
}
const times = (a: number, b: number) => (a && b ? EXP[(LOG[a] + LOG[b]) % 255] : 0);

function errorBytes(data: number[], count: number): number[] {
  let generator = [1];
  for (let i = 0; i < count; i++) {
    const next = [...generator, 0];
    generator.forEach((g, j) => (next[j + 1] ^= times(g, EXP[i])));
    generator = next;
  }
  const rest = [...data, ...Array<number>(count).fill(0)];
  for (let i = 0; i < data.length; i++) {
    const lead = rest[i];
    if (lead) generator.forEach((g, j) => (rest[i + j] ^= times(g, lead)));
  }
  return rest.slice(data.length);
}

/** The code as rows of dark (true) and light squares, without the light border it needs around it. */
export function qrCode(text: string): boolean[][] {
  const bytes = [...new TextEncoder().encode(text)];
  const version = SIZES.findIndex(([room]) => bytes.length + 2 <= room) + 1;
  if (!version) throw new Error("Too long for a QR code");
  const [room, correcting] = SIZES[version - 1];

  // "0100" for bytes, their number, the bytes, "0000" to end; then two bytes in turn fill the room
  const nibbles = [4, bytes.length >> 4, bytes.length & 15, ...bytes.flatMap((b) => [b >> 4, b & 15]), 0];
  const data: number[] = [];
  for (let i = 0; i < nibbles.length; i += 2) data.push((nibbles[i] << 4) | nibbles[i + 1]);
  for (let pad = 0xec; data.length < room; pad ^= 0xec ^ 0x11) data.push(pad);
  const all = [...data, ...errorBytes(data, correcting)];

  const size = 17 + 4 * version;
  const grid: (boolean | null)[][] = Array.from({ length: size }, () => Array<boolean | null>(size).fill(null));
  const square = (row: number, col: number, reach: number) => {
    // Rings around a middle: the three big corners (reach 4, with a light edge) and the small one (reach 2)
    for (let r = -reach; r <= reach; r++) {
      for (let c = -reach; c <= reach; c++) {
        const ring = Math.max(Math.abs(r), Math.abs(c));
        if (grid[row + r] && col + c >= 0 && col + c < size) grid[row + r][col + c] = reach === 4 ? ring !== 2 && ring !== 4 : ring !== 1;
      }
    }
  };
  square(3, 3, 4);
  square(3, size - 4, 4);
  square(size - 4, 3, 4);
  if (version > 1) square(size - 7, size - 7, 2);
  for (let i = 8; i < size - 8; i++) grid[6][i] = grid[i][6] = i % 2 === 0;

  // What a reader needs to know first, twice: correction L and pattern 0
  const format = 0b111011111000100;
  for (let i = 0; i < 15; i++) {
    const dark = Boolean((format >> i) & 1);
    grid[i < 6 ? i : i < 8 ? i + 1 : size - 15 + i][8] = dark;
    grid[8][i < 8 ? size - 1 - i : i < 9 ? 7 : 14 - i] = dark;
  }
  grid[size - 8][8] = true;

  // The bits go up and down in columns two wide, from the right, past everything above
  let bit = 0;
  for (let right = size - 1; right > 0; right -= 2) {
    if (right === 6) right--;
    const up = ((right + 1) & 2) === 0;
    for (let i = 0; i < size; i++) {
      const row = up ? size - 1 - i : i;
      for (const col of [right, right - 1]) {
        if (grid[row][col] !== null) continue;
        const dark = Boolean(((all[bit >> 3] ?? 0) >> (7 - (bit & 7))) & 1);
        grid[row][col] = dark !== ((row + col) % 2 === 0);
        bit++;
      }
    }
  }
  return grid as boolean[][];
}
