import { useMemo } from 'react';
import { FlamegraphData, FrameNode } from '../types';
import { searchNodes } from '../utils/parseFolded';

interface SidebarProps {
  data: FlamegraphData | null;
  searchQuery: string;
  onNodeClick: (node: FrameNode, event: React.MouseEvent) => void;
}

function NodeItem({ node, depth, onClick, isMatch }: { node: FrameNode; depth: number; onClick: (event: React.MouseEvent) => void; isMatch: boolean }) {
  const hasChildren = node.children && node.children.length > 0;
  
  return (
    <div className="sidebar-node" style={{ paddingLeft: `${depth * 16}px` }}>
      <button
        className={`node-btn ${isMatch ? 'match' : ''}`}
        onClick={(e) => onClick(e)}
        title={`${node.name} (${node.value} samples, ${node.selfValue} self)`}
      >
        {hasChildren && (
          <span className="expand-icon" aria-hidden="true">▶</span>
        )}
        <span className="node-name">{node.name}</span>
        <span className="node-value">{node.value}</span>
        {node.selfValue > 0 && <span className="node-self">({node.selfValue} self)</span>}
      </button>
      {hasChildren && (
        <div className="sidebar-children">
          {node.children!.map((child) => (
            <NodeItem
              key={child.name + child.depth}
              node={child}
              depth={depth + 1}
              onClick={(e) => onClick(e)}
              isMatch={isMatch}
            />
          ))}
        </div>
      )}
    </div>
  );
}

export function Sidebar({ data, searchQuery, onNodeClick }: SidebarProps) {
  const matches = useMemo(() => {
    if (!data || !searchQuery) return new Set<FrameNode>();
    const results = searchNodes(data.root, searchQuery);
    return new Set(results.map(r => r.node));
  }, [data, searchQuery]);

  const isMatch = (node: FrameNode) => matches.has(node);

  if (!data) {
    return (
      <aside className="sidebar" role="complementary" aria-label="Call stack">
        <p className="sidebar-empty">Load a .folded file to view call stacks</p>
      </aside>
    );
  }

  return (
    <aside className="sidebar" role="complementary" aria-label="Call stack">
      <div className="sidebar-header">
        <h2>Call Stack</h2>
        <div className="sidebar-stats">
          <span>Total: {data.totalSamples} samples</span>
          <span>Max depth: {data.maxDepth}</span>
        </div>
      </div>
      <div className="sidebar-content">
        {data.root.children?.map((child) => (
          <NodeItem
            key={child.name + child.depth}
            node={child}
            depth={0}
            onClick={(e) => onNodeClick(child, e)}
            isMatch={isMatch(child)}
          />
        ))}
      </div>
    </aside>
  );
}