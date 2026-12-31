import { useEffect, useRef, useMemo } from 'react';
import * as d3 from 'd3';
import { FlamegraphData, FrameNode } from '../types';
import { flattenTree } from '../utils/parseFolded';

interface FlamegraphViewProps {
  data: FlamegraphData;
  searchQuery: string;
  colorBy: 'module' | 'package' | 'self';
  onNodeClick: (node: FrameNode, event: React.MouseEvent) => void;
  onNodeHover: (node: FrameNode, position: { x: number; y: number }) => void;
  onNodeLeave: () => void;
}

interface HierarchyNodeData extends FrameNode {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

export function FlamegraphView({
  data,
  searchQuery,
  colorBy,
  onNodeClick,
  onNodeHover,
  onNodeLeave,
}: FlamegraphViewProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const svgRef = useRef<SVGSVGElement | null>(null);
  const zoomRef = useRef<d3.ZoomBehavior<SVGSVGElement, unknown> | null>(null);

  const searchMatches = useMemo(() => {
    if (!searchQuery) return new Set<string>();
    const allNodes = flattenTree(data.root);
    return new Set(
      allNodes
        .filter(n => n.name.toLowerCase().includes(searchQuery.toLowerCase()))
        .map(n => `${n.name}-${n.depth}-${n.value}`)
    );
  }, [data, searchQuery]);

  useEffect(() => {
    if (!containerRef.current) return;

    const container = containerRef.current;
    const width = container.clientWidth;
    const height = container.clientHeight;
    const cellHeight = 18;
    const minFrameWidth = 2;

    const root = d3.hierarchy(data.root, d => d.children)
      .sum(d => d.value)
      .sort((a, b) => (b.data.value ?? 0) - (a.data.value ?? 0));

    const partition = d3.partition<FrameNode>()
      .size([width, (data.maxDepth + 1) * cellHeight])
      .padding(0)
      .round(true);

    partition(root);

    const svg = d3.select(container)
      .append('svg')
      .attr('width', width)
      .attr('height', height)
      .attr('viewBox', [0, 0, width, (data.maxDepth + 1) * cellHeight])
      .style('overflow', 'visible');

    const svgElement = svg.node() as SVGSVGElement;
    svgRef.current = svgElement;

    const g = svg.append('g');

    const colorScale = {
      stdlib: '#4a90d9',
      app: '#e67e22',
      native: '#27ae60',
      unknown: '#95a5a6',
    };

    const selfColorScale = d3.scaleSequential()
      .domain([0, data.totalSamples])
      .interpolator(d3.interpolateViridis);

    function getColor(node: FrameNode): string {
      if (colorBy === 'self') {
        return selfColorScale(node.selfValue);
      }
      if (colorBy === 'package') {
        const hash = node.packageName?.split('').reduce((a, b) => a + b.charCodeAt(0), 0) || 0;
        const colors = ['#4a90d9', '#e67e22', '#27ae60', '#8e44ad', '#e74c3c', '#16a085', '#f39c12', '#95a5a6'];
        return colors[hash % colors.length];
      }
      return colorScale[node.moduleType] || colorScale.unknown;
    }

    const descendants = root.descendants().slice(1) as d3.HierarchyNode<FrameNode>[];

    g.selectAll('rect')
      .data(descendants)
      .join('rect')
      .attr('x', d => (d as unknown as HierarchyNodeData).x0)
      .attr('y', d => (d as unknown as HierarchyNodeData).y0)
      .attr('width', d => Math.max(minFrameWidth, (d as unknown as HierarchyNodeData).x1 - (d as unknown as HierarchyNodeData).x0))
      .attr('height', d => (d as unknown as HierarchyNodeData).y1 - (d as unknown as HierarchyNodeData).y0)
      .attr('fill', d => getColor(d.data))
      .attr('stroke', '#fff')
      .attr('stroke-width', 0.5)
      .style('cursor', 'pointer')
      .on('click', (event, d) => {
        event.stopPropagation();
        onNodeClick(d.data, event as unknown as React.MouseEvent);
      })
      .on('mouseenter', (event, d) => {
        onNodeHover(d.data, { x: event.clientX, y: event.clientY });
      })
      .on('mouseleave', () => {
        onNodeLeave();
      })
      .append('title')
      .text(d => `${d.data.name}: ${d.data.value} samples (${d.data.selfValue} self)`);

    g.selectAll('text')
      .data(descendants)
      .join('text')
      .attr('x', d => (d as unknown as HierarchyNodeData).x0 + 4)
      .attr('y', d => (d as unknown as HierarchyNodeData).y0 + cellHeight * 0.7)
      .attr('font-size', '11px')
      .attr('fill', d => {
        const width = Math.max(minFrameWidth, (d as unknown as HierarchyNodeData).x1 - (d as unknown as HierarchyNodeData).x0);
        return width < 30 ? 'transparent' : '#fff';
      })
      .attr('pointer-events', 'none')
      .text(d => {
        const width = Math.max(minFrameWidth, (d as unknown as HierarchyNodeData).x1 - (d as unknown as HierarchyNodeData).x0);
        return width < 30 ? '' : d.data.name;
      });

    if (searchQuery) {
      (g.selectAll('rect') as d3.Selection<SVGRectElement, d3.HierarchyNode<FrameNode>, SVGGElement, unknown>)
        .filter(d => !searchMatches.has(`${d.data.name}-${d.data.depth}-${d.data.value}`))
        .style('opacity', 0.3);
    }

    const zoom = d3.zoom<SVGSVGElement, unknown>()
      .scaleExtent([1, 50])
      .translateExtent([[0, 0], [width, (data.maxDepth + 1) * cellHeight]])
      .on('zoom', (event) => {
        g.attr('transform', event.transform);
      });

    zoomRef.current = zoom;
    svg.call(zoom);

    const handleWheel = (event: WheelEvent) => {
      if (event.ctrlKey || event.metaKey) {
        event.preventDefault();
      }
    };

    container.addEventListener('wheel', handleWheel, { passive: false });

    return () => {
      container.removeEventListener('wheel', handleWheel);
      svg.remove();
    };
  }, [data, searchQuery, colorBy, onNodeClick, onNodeHover, onNodeLeave, searchMatches]);

  const handleResetZoom = () => {
    if (svgRef.current && zoomRef.current) {
      d3.select(svgRef.current).transition().duration(300).call(
        zoomRef.current.transform,
        d3.zoomIdentity
      );
    }
  };

  return (
    <div className="flamegraph-view" ref={containerRef}>
      <div className="flamegraph-controls">
        <button className="btn btn-secondary" onClick={handleResetZoom} disabled={!zoomRef.current}>
          Reset Zoom
        </button>
        <span className="zoom-info">
          Scroll to zoom, drag to pan
        </span>
      </div>
    </div>
  );
}