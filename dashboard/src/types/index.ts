export interface FrameNode {
  name: string;
  value: number;
  children?: FrameNode[];
  depth: number;
  moduleType: 'stdlib' | 'app' | 'native' | 'unknown';
  packageName?: string;
  selfValue: number;
  x?: number;
  y?: number;
  width?: number;
  height?: number;
}

export interface FlamegraphData {
  root: FrameNode;
  totalSamples: number;
  maxDepth: number;
  modules: Map<string, ModuleInfo>;
}

export interface ModuleInfo {
  name: string;
  type: 'stdlib' | 'app' | 'native' | 'unknown';
  sampleCount: number;
  frameCount: number;
}

export type Theme = 'light' | 'dark';

export interface SearchMatch {
  node: FrameNode;
  path: FrameNode[];
}

export interface ColorScale {
  stdlib: string;
  app: string;
  native: string;
  unknown: string;
}