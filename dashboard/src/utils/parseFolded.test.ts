import { describe, it, expect } from 'vitest';
import { parseFoldedData, countNodes, flattenTree, searchNodes } from './parseFolded';

const sampleFoldedData = `func_a;func_b;func_c 100
func_a;func_b;func_d 50
func_a;func_e 30
func_x;func_y 20
main;func_a 10
main;func_x 5`;

describe('parseFoldedData', () => {
  it('parses folded format correctly', () => {
    const data = parseFoldedData(sampleFoldedData);
    
    expect(data.totalSamples).toBe(215);
    expect(data.maxDepth).toBe(3); // func_a -> func_b -> func_c = 3 levels
    expect(data.root.name).toBe('root');
    expect(data.root.value).toBe(215);
    expect(data.root.children).toBeDefined();
    expect(data.root.children!.length).toBe(3); // func_a, func_x, main (sorted by value)
    expect(data.root.children![0].name).toBe('func_a'); // highest value
  });

  it('creates correct hierarchy', () => {
    const data = parseFoldedData(sampleFoldedData);
    const funcANode = data.root.children!.find(c => c.name === 'func_a')!;
    
    expect(funcANode.name).toBe('func_a');
    expect(funcANode.value).toBe(180); // 100 + 50 + 30
    expect(funcANode.children).toBeDefined();
    expect(funcANode.children!.length).toBe(2); // func_b, func_e
    
    const funcB = funcANode.children!.find(c => c.name === 'func_b')!;
    expect(funcB.value).toBe(150); // 100 + 50
    expect(funcB.children).toBeDefined();
    expect(funcB.children!.length).toBe(2); // func_c, func_d
  });

  it('calculates self values correctly', () => {
    const data = parseFoldedData(sampleFoldedData);
    const funcANode = data.root.children!.find(c => c.name === 'func_a')!;
    const funcB = funcANode.children!.find(c => c.name === 'func_b')!;
    const funcC = funcB.children!.find(c => c.name === 'func_c')!;
    const funcD = funcB.children!.find(c => c.name === 'func_d')!;
    const funcE = funcANode.children!.find(c => c.name === 'func_e')!;
    const funcX = data.root.children!.find(c => c.name === 'func_x')!;
    const funcY = funcX.children!.find(c => c.name === 'func_y')!;
    
    expect(funcC.selfValue).toBe(100);
    expect(funcD.selfValue).toBe(50);
    expect(funcE.selfValue).toBe(30);
    expect(funcY.selfValue).toBe(20);
    expect(funcB.selfValue).toBe(0);
    expect(funcANode.selfValue).toBe(0);
    expect(funcX.selfValue).toBe(0);
  });

  it('classifies stdlib modules', () => {
    const stdlibData = `os.path.join 100
sys.exit 50
json.loads 30`;
    
    const data = parseFoldedData(stdlibData);
    const funcANode = data.root.children!.find(c => c.name === 'os.path.join')!;
    expect(funcANode.moduleType).toBe('stdlib');
    
    const sysNode = data.root.children!.find(c => c.name === 'sys.exit')!;
    expect(sysNode.moduleType).toBe('stdlib');
    
    const jsonNode = data.root.children!.find(c => c.name === 'json.loads')!;
    expect(jsonNode.moduleType).toBe('stdlib');
  });

  it('classifies native modules', () => {
    const nativeData = `_io.open 100
_ssl.wrap 50
builtins.print 30`;
    
    const data = parseFoldedData(nativeData);
    const ioNode = data.root.children!.find(c => c.name === '_io.open')!;
    expect(ioNode.moduleType).toBe('native');
    
    const sslNode = data.root.children!.find(c => c.name === '_ssl.wrap')!;
    expect(sslNode.moduleType).toBe('native');
    
    const builtinsNode = data.root.children!.find(c => c.name === 'builtins.print')!;
    expect(builtinsNode.moduleType).toBe('native');
  });

  it('extracts package names', () => {
    const data = parseFoldedData(sampleFoldedData);
    const funcANode = data.root.children!.find(c => c.name === 'func_a')!;
    
    expect(funcANode.packageName).toBe('func_a');
  });
});

describe('countNodes', () => {
  it('counts all nodes in tree', () => {
    const data = parseFoldedData(sampleFoldedData);
    const count = countNodes(data.root);
    
    expect(count).toBeGreaterThan(0);
    
    const flattened = flattenTree(data.root);
    expect(count).toBe(flattened.length);
  });

  it('counts single node', () => {
    const singleNode = {
      name: 'test',
      value: 10,
      children: [],
      depth: 0,
      moduleType: 'unknown' as const,
      selfValue: 10,
    };
    
    expect(countNodes(singleNode)).toBe(1);
  });
});

describe('flattenTree', () => {
  it('flattens tree to array', () => {
    const data = parseFoldedData(sampleFoldedData);
    const flattened = flattenTree(data.root);
    
    expect(Array.isArray(flattened)).toBe(true);
    expect(flattened.length).toBe(countNodes(data.root));
    expect(flattened[0]).toBe(data.root);
  });
});

describe('searchNodes', () => {
  it('finds matching nodes', () => {
    const data = parseFoldedData(sampleFoldedData);
    const results = searchNodes(data.root, 'func_b');
    
    expect(results.length).toBe(1);
    expect(results[0].node.name).toBe('func_b');
    expect(results[0].path.length).toBe(3); // root -> func_a -> func_b
  });

  it('finds multiple matches', () => {
    const data = parseFoldedData(sampleFoldedData);
    const results = searchNodes(data.root, 'func');
    
    expect(results.length).toBeGreaterThan(1);
    results.forEach(r => {
      expect(r.node.name.toLowerCase()).toContain('func');
    });
  });

  it('returns empty for no matches', () => {
    const data = parseFoldedData(sampleFoldedData);
    const results = searchNodes(data.root, 'nonexistent');
    
    expect(results.length).toBe(0);
  });

  it('is case insensitive', () => {
    const data = parseFoldedData(sampleFoldedData);
    const results = searchNodes(data.root, 'FUNC_B');
    
    expect(results.length).toBe(1);
    expect(results[0].node.name).toBe('func_b');
  });

  it('includes path to node', () => {
    const data = parseFoldedData(sampleFoldedData);
    const results = searchNodes(data.root, 'func_c');
    
    expect(results.length).toBe(1);
    const path = results[0].path;
    expect(path.map(n => n.name)).toEqual(['root', 'func_a', 'func_b', 'func_c']);
  });
});