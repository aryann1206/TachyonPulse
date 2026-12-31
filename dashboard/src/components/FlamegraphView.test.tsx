import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen } from '@testing-library/react';
import { FlamegraphView } from './FlamegraphView';
import { FlamegraphData, FrameNode } from '../types';
import { parseFoldedData, countNodes, flattenTree } from '../utils/parseFolded';

const sampleFoldedData = `func_a;func_b;func_c 100
func_a;func_b;func_d 50
func_a;func_e 30
func_x;func_y 20
main;func_a 10
main;func_x 5`;

const createTestData = (): FlamegraphData => {
  return parseFoldedData(sampleFoldedData);
};

describe('FlamegraphView', () => {
  let testData: FlamegraphData;

  beforeEach(() => {
    testData = createTestData();
    vi.useFakeTimers();
  });

  it('renders without crashing', () => {
    const onNodeClick = vi.fn();
    const onNodeHover = vi.fn();
    const onNodeLeave = vi.fn();

    render(
      <FlamegraphView
        data={testData}
        searchQuery=""
        colorBy="module"
        onNodeClick={onNodeClick}
        onNodeHover={onNodeHover}
        onNodeLeave={onNodeLeave}
      />
    );

    expect(screen.getByText('Reset Zoom')).toBeInTheDocument();
    expect(screen.getByText('Scroll to zoom, drag to pan')).toBeInTheDocument();
  });

  it('has correct node count from parsed data', () => {
    const nodeCount = countNodes(testData.root);
    const flattenedNodes = flattenTree(testData.root);
    
    expect(nodeCount).toBe(flattenedNodes.length);
    expect(nodeCount).toBeGreaterThan(0);
  });

  it('parses folded data correctly', () => {
    expect(testData.totalSamples).toBe(215);
    expect(testData.maxDepth).toBe(3);
    expect(testData.root.name).toBe('root');
    expect(testData.root.value).toBe(215);
  });

  it('counts modules correctly', () => {
    const modules = Array.from(testData.modules.entries());
    expect(modules.length).toBeGreaterThan(0);
    
    // Module samples are counted per frame occurrence
    const totalModuleSamples = modules.reduce((sum, [, info]) => sum + info.sampleCount, 0);
    // Total module samples = sum of all frame occurrences * their counts
    expect(totalModuleSamples).toBeGreaterThan(0);
  });

  it('calculates self values correctly', () => {
    const findNode = (name: string, node: FrameNode = testData.root): FrameNode | null => {
      if (node.name === name) return node;
      if (node.children) {
        for (const child of node.children) {
          const found = findNode(name, child);
          if (found) return found;
        }
      }
      return null;
    };

    const funcC = findNode('func_c');
    const funcB = findNode('func_b');
    const funcA = findNode('func_a');

    expect(funcC).not.toBeNull();
    expect(funcC!.selfValue).toBe(100);
    expect(funcC!.value).toBe(100);

    expect(funcB).not.toBeNull();
    expect(funcB!.selfValue).toBe(0);
    expect(funcB!.value).toBe(150);

    expect(funcA).not.toBeNull();
    expect(funcA!.selfValue).toBe(0);
    expect(funcA!.value).toBe(180);
  });

  it('search filtering works', () => {
    const results = searchNodes(testData.root, 'func_b');
    expect(results.length).toBe(1);
    expect(results[0].node.name).toBe('func_b');
  });
});

function searchNodes(node: FrameNode, query: string, path: FrameNode[] = []): { node: FrameNode; path: FrameNode[] }[] {
  const results: { node: FrameNode; path: FrameNode[] }[] = [];
  const currentPath = [...path, node];
  
  if (node.name.toLowerCase().includes(query.toLowerCase())) {
    results.push({ node, path: currentPath });
  }
  
  if (node.children) {
    for (const child of node.children) {
      results.push(...searchNodes(child, query, currentPath));
    }
  }
  
  return results;
}