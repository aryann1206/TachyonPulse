import { FrameNode } from '../types';

export function getColorForNode(node: FrameNode, colorBy: 'module' | 'package' | 'self', totalSamples: number): string {
  const moduleColors: Record<string, string> = {
    stdlib: '#4a90d9',
    app: '#e67e22',
    native: '#27ae60',
    unknown: '#95a5a6',
  };

  if (colorBy === 'self') {
    const ratio = totalSamples > 0 ? node.selfValue / totalSamples : 0;
    return viridisColor(ratio);
  }

  if (colorBy === 'package') {
    const hash = node.packageName?.split('').reduce((a, b) => a + b.charCodeAt(0), 0) || 0;
    const colors = ['#4a90d9', '#e67e22', '#27ae60', '#8e44ad', '#e74c3c', '#16a085', '#f39c12', '#95a5a6'];
    return colors[hash % colors.length];
  }

  return moduleColors[node.moduleType] || moduleColors.unknown;
}

function viridisColor(t: number): string {
  const clamped = Math.max(0, Math.min(1, t));
  
  const viridisStops: Array<[number, [number, number, number]]> = [
    [0.00, [68, 1, 84]],
    [0.25, [59, 82, 139]],
    [0.50, [33, 145, 140]],
    [0.75, [94, 201, 98]],
    [1.00, [253, 231, 37]],
  ];

  for (let i = 0; i < viridisStops.length - 1; i++) {
    const [t1, c1] = viridisStops[i];
    const [t2, c2] = viridisStops[i + 1];
    
    if (clamped >= t1 && clamped <= t2) {
      const localT = (clamped - t1) / (t2 - t1);
      const r = Math.round(c1[0] + (c2[0] - c1[0]) * localT);
      const g = Math.round(c1[1] + (c2[1] - c1[1]) * localT);
      const b = Math.round(c1[2] + (c2[2] - c1[2]) * localT);
      return `rgb(${r}, ${g}, ${b})`;
    }
  }

  return 'rgb(68, 1, 84)';
}

export function getModuleColor(moduleType: string): string {
  const colors: Record<string, string> = {
    stdlib: '#4a90d9',
    app: '#e67e22',
    native: '#27ae60',
    unknown: '#95a5a6',
  };
  return colors[moduleType] || colors.unknown;
}