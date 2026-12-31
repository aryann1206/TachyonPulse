import { FrameNode, FlamegraphData, ModuleInfo } from '../types';

const STDLIB_MODULES = new Set([
  'os', 'sys', 'io', 'math', 'random', 'datetime', 'time', 'collections',
  'itertools', 'functools', 'operator', 'pathlib', 'json', 'csv', 're',
  'hashlib', 'base64', 'urllib', 'http', 'socket', 'ssl', 'asyncio',
  'threading', 'multiprocessing', 'subprocess', 'tempfile', 'shutil',
  'glob', 'fnmatch', 'linecache', 'pickle', 'copy', 'pprint', 'textwrap',
  'string', 'numbers', 'fractions', 'decimal', 'statistics', 'uuid',
  'dataclasses', 'typing', 'inspect', 'ast', 'dis', 'opcode', 'importlib',
  'pkgutil', 'modulefinder', 'runpy', 'zipimport', 'code', 'codeop',
  'warnings', 'contextlib', 'abc', 'atexit', 'traceback', 'gc', 'weakref',
  'copyreg', 'reprlib', 'enum', 'graphlib', 'zoneinfo', 'tomllib',
]);

const NATIVE_MODULES = new Set([
  '_io', '_stat', '_collections', '_functools', '_operator', '_heapq',
  '_bisect', '_random', '_string', '_sre', '_codecs', '_json', '_csv',
  '_hashlib', '_ssl', '_socket', '_asyncio', '_thread', '_multiprocessing',
  '_posixsubprocess', '_weakref', '_abc', '_zoneinfo', 'builtins',
  'posix', 'nt', 'pwd', 'grp', 'termios', 'resource', 'syslog',
]);

function classifyModule(name: string): 'stdlib' | 'app' | 'native' | 'unknown' {
  const parts = name.split('.');
  const firstPart = parts[0];
  
  if (NATIVE_MODULES.has(firstPart) || name.startsWith('_')) {
    return 'native';
  }
  
  if (STDLIB_MODULES.has(firstPart)) {
    return 'stdlib';
  }
  
  if (firstPart === 'tachyonpulse' || firstPart === 'myapp' || firstPart === 'app') {
    return 'app';
  }
  
  return 'unknown';
}

function extractPackageName(name: string): string {
  const parts = name.split('.');
  return parts[0];
}

export function parseFoldedData(content: string): FlamegraphData {
  const lines = content.trim().split('\n');
  const root: FrameNode = {
    name: 'root',
    value: 0,
    children: [],
    depth: 0,
    moduleType: 'unknown',
    selfValue: 0,
  };
  
  const modules = new Map<string, ModuleInfo>();
  let totalSamples = 0;
  let maxDepth = 0;

  for (const line of lines) {
    if (!line.trim()) continue;
    
    const [stackPart, countStr] = line.split(' ');
    const count = parseInt(countStr, 10);
    
    if (isNaN(count)) continue;
    
    totalSamples += count;
    const frames = stackPart.split(';'); // folded format is root->leaf (top of stack to bottom)
    
    let currentNode = root;
    currentNode.value += count;
    
    for (let i = 0; i < frames.length; i++) {
      const frameName = frames[i];
      const moduleType = classifyModule(frameName);
      const packageName = extractPackageName(frameName);
      
      maxDepth = Math.max(maxDepth, i + 1);
      
      let childNode = currentNode.children?.find(c => c.name === frameName);
      
      if (!childNode) {
        childNode = {
          name: frameName,
          value: 0,
          children: [],
          depth: i + 1,
          moduleType,
          packageName,
          selfValue: 0,
        };
        currentNode.children!.push(childNode);
      }
      
      childNode.value += count;
      
      if (i === frames.length - 1) {
        childNode.selfValue += count;
      }
      
      currentNode = childNode;
      
      const moduleKey = packageName;
      const existingModule = modules.get(moduleKey);
      if (existingModule) {
        existingModule.sampleCount += count;
        existingModule.frameCount += 1;
      } else {
        modules.set(moduleKey, {
          name: moduleKey,
          type: moduleType,
          sampleCount: count,
          frameCount: 1,
        });
      }
    }
  }

  root.value = totalSamples;
  
  return {
    root,
    totalSamples,
    maxDepth,
    modules,
  };
}

export function countNodes(node: FrameNode): number {
  let count = 1;
  if (node.children) {
    for (const child of node.children) {
      count += countNodes(child);
    }
  }
  return count;
}

export function flattenTree(node: FrameNode): FrameNode[] {
  const result: FrameNode[] = [node];
  if (node.children) {
    for (const child of node.children) {
      result.push(...flattenTree(child));
    }
  }
  return result;
}

export function searchNodes(
  node: FrameNode,
  query: string,
  path: FrameNode[] = []
): { node: FrameNode; path: FrameNode[] }[] {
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