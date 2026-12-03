import { memo, useLayoutEffect, useMemo, useRef, useState } from "react";
import {
  flexRender,
  getCoreRowModel,
  getPaginationRowModel,
  getSortedRowModel,
  useReactTable,
  type ColumnDef,
  type SortingState,
} from "@tanstack/react-table";

export type GridRow = Record<string, string | number | null>;
type Format = (value: string | number, row: GridRow) => string;
const noFormats: Record<string, Format> = {};
const pageSize = 40;
const collator = new Intl.Collator("en-IN", {
  numeric: true,
  sensitivity: "base",
});
const decimal = /^-?\d+(?:\.\d+)?$/;
export const Grid = memo(function Grid({
  rows,
  label,
  formats = noFormats,
  identify,
}: {
  rows: GridRow[];
  label?: string;
  formats?: Record<string, Format>;
  identify?: (row: GridRow) => string;
}) {
  const [sorting, setSorting] = useState<SortingState>([]);
  // Reuse column renderers when a quote update changes only the values.
  const schema = useMemo(
    () =>
      JSON.stringify(
        Array.from(new Set(rows.flatMap(Object.keys))).filter(
          (key) => key !== "_rowId",
        ),
      ),
    [rows],
  );
  const rowIds = useMemo(() => {
    if (!identify) return;
    const counts = new Map<string, number>();
    return rows.map((row) => {
      const key = identify(row),
        count = counts.get(key) ?? 0;
      counts.set(key, count + 1);
      return JSON.stringify([key, count]);
    });
  }, [rows, identify]);
  const columns = useMemo<ColumnDef<GridRow>[]>(
    () =>
      (JSON.parse(schema) as string[]).map((key) => ({
        id: key,
        accessorFn: (row) => row[key] ?? undefined,
        header: key.replace(/([a-z])([A-Z])/g, "$1 $2").replaceAll("_", " "),
        sortUndefined: "last",
        sortingFn: (a, b, id) => {
          const left = a.getValue<string | number>(id),
            right = b.getValue<string | number>(id);
          if (
            (typeof left === "number" || decimal.test(left)) &&
            (typeof right === "number" || decimal.test(right))
          )
            return Number(left) - Number(right);
          return collator.compare(String(left), String(right));
        },
        cell: ({ row }) => {
          const value = row.original[key];
          return value == null
            ? "Unknown"
            : (formats[key]?.(value, row.original) ?? String(value));
        },
      })),
    [schema, formats],
  );
  const table = useReactTable({
    data: rows,
    columns,
    state: { sorting },
    onSortingChange: setSorting,
    getRowId: rowIds ? (_, index) => rowIds[index] : undefined,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
    getPaginationRowModel: getPaginationRowModel(),
    initialState: { pagination: { pageIndex: 0, pageSize } },
    autoResetPageIndex: false,
  });
  const scroll = useRef<HTMLDivElement>(null);
  const anchor = useRef<{ id: string; offset: number } | null>(null);
  const page = table.getState().pagination.pageIndex;
  const pages = table.getPageCount();
  useLayoutEffect(() => {
    if (page >= Math.max(1, pages)) table.setPageIndex(Math.max(0, pages - 1));
    const el = scroll.current;
    if (!identify || !anchor.current || !el) return;
    const tr = Array.from(el.querySelectorAll("tbody tr")).find(
      (node) => node.getAttribute("data-row") === anchor.current?.id,
    );
    if (tr)
      el.scrollTop +=
        tr.getBoundingClientRect().top -
        el.getBoundingClientRect().top -
        anchor.current.offset;
  }, [rows, page, pages, identify, table]);
  function rememberScroll() {
    const el = scroll.current;
    anchor.current = null;
    if (!el || !identify || el.scrollTop < 1) return;
    const top = el.getBoundingClientRect().top;
    const headerHeight = el.querySelector("thead")?.clientHeight ?? 0;
    const row = Array.from(
      el.querySelectorAll<HTMLTableRowElement>("tbody tr"),
    ).find((tr) => tr.getBoundingClientRect().bottom > top + headerHeight);
    if (row)
      anchor.current = {
        id: row.dataset.row!,
        offset: row.getBoundingClientRect().top - top,
      };
  }
  function goToPage(index: number) {
    anchor.current = null;
    if (scroll.current) scroll.current.scrollTop = 0;
    table.setPageIndex(index);
  }
  if (!rows.length) return <p className="help">No rows in this snapshot.</p>;
  return (
    <>
      <div className="dataGrid" ref={scroll} onScroll={rememberScroll}>
        <table aria-label={label}>
          <thead>
            {table.getHeaderGroups().map((group) => (
              <tr key={group.id}>
                {group.headers.map((h) => {
                  const sort = h.column.getIsSorted();
                  return (
                    <th
                      key={h.id}
                      scope="col"
                      aria-sort={
                        sort === "asc"
                          ? "ascending"
                          : sort === "desc"
                            ? "descending"
                            : "none"
                      }
                    >
                      <button
                        onClick={(event) => {
                          goToPage(0);
                          h.column.getToggleSortingHandler()?.(event);
                        }}
                      >
                        {flexRender(h.column.columnDef.header, h.getContext())}
                        <span aria-hidden="true">
                          {sort === "asc"
                            ? "â†‘"
                            : sort === "desc"
                              ? "â†“"
                              : "â†•"}
                        </span>
                      </button>
                    </th>
                  );
                })}
              </tr>
            ))}
          </thead>
          <tbody>
            {table.getRowModel().rows.map((row) => (
              <tr key={row.id} data-row={row.id}>
                {row.getVisibleCells().map((cell) => (
                  <td key={cell.id}>
                    {flexRender(cell.column.columnDef.cell, cell.getContext())}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {pages > 1 && (
        <div className="gridPager">
          <button disabled={!page} onClick={() => goToPage(page - 1)}>
            Previous rows
          </button>
          <span>
            Page {page + 1} of {pages} Â· {rows.length} rows
          </span>
          <button
            disabled={page + 1 >= pages}
            onClick={() => goToPage(page + 1)}
          >
            Next rows
          </button>
        </div>
      )}
    </>
  );
});
