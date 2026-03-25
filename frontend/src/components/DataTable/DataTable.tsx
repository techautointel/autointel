// Reusable server-driven `<DataTable>` primitive (table-foundation T05).
//
// Composes:
//   - `@tanstack/react-table` v8 (headless: state, columns, flexRender)
//   - Chakra UI v3 `Table.*` namespace components for markup
//   - `lib/table.ts` query-options + URL/wire codec for the transport
//   - `useDebouncedValue` (T04) for the search box and per-column filter inputs
//
// Implements REQ-5 (mount + types), REQ-6 (paginate + disable-while-fetching),
// REQ-7 (single-column sort toggle asc -> desc -> none), REQ-8 (debounced
// search), REQ-9 (per-column filter row), REQ-10 (loading / error / empty
// placeholders with byte-exact frozen strings).
//
// REQ-11 (URL-state sync) is intentionally NOT wired here: the component is
// router-agnostic so unit tests don't need a TanStack Router context. The
// route file owns `useSearch` / `validateSearch` / `router.navigate` and feeds
// them in via `initialState` + `onQueryChange`. The integration test (T07)
// supplies the URL bridge.

import { Box, Button, HStack, Input, Spinner, Table, Text } from "@chakra-ui/react"
import { useQuery } from "@tanstack/react-query"
import {
  type ColumnDef,
  flexRender,
  getCoreRowModel,
  type SortingState,
  useReactTable,
} from "@tanstack/react-table"
import { useEffect, useMemo, useRef, useState } from "react"

import { useDebouncedValue } from "@/hooks/useDebouncedValue"
import { dataTableQueryOptions, PAGE_SIZE, type Page, type TableQuery } from "@/lib/table"

const DEBOUNCE_MS = 300

export interface DataTableProps<TRow> {
  /** Column definitions typed via TanStack Table v8's `ColumnDef`. */
  columns: ColumnDef<TRow, unknown>[] | ColumnDef<TRow, string>[]
  /** Endpoint URL the table fetches against (e.g. `/api/v1/things`). */
  endpoint: string
  /**
   * react-query queryKey base. The component composes the live `TableQuery`
   * onto this base so the cache is keyed per (page, sort, search, filters).
   */
  queryKey: readonly unknown[]
  /** Optional starting query (route file is the canonical source via `useSearch`). */
  initialState?: Partial<TableQuery>
  /** Optional callback fired when the table mutates its query (sort / page / filter / search). */
  onQueryChange?: (query: TableQuery) => void
}

interface ColumnMetaShape {
  filterable?: boolean
}

function buildInitialQuery(initial: Partial<TableQuery> | undefined): TableQuery {
  return {
    page: initial?.page ?? 1,
    pageSize: initial?.pageSize ?? PAGE_SIZE,
    sort: initial?.sort,
    search: initial?.search,
    filters: initial?.filters ?? {},
  }
}

function sortToSortingState(sort: string | undefined): SortingState {
  if (!sort) return []
  if (sort.startsWith("-")) return [{ id: sort.slice(1), desc: true }]
  return [{ id: sort, desc: false }]
}

export function DataTable<TRow>(props: DataTableProps<TRow>): JSX.Element {
  const { columns, endpoint, queryKey, initialState, onQueryChange } = props

  // Live table-query state. Initial state comes from the route via props;
  // every mutation pushes through `setQueryState` (a pure state setter — no
  // side effects). A separate `useEffect` keyed on `query` fires `onQueryChange`
  // AFTER commit so the router-side `navigate(...)` does not run inside
  // DataTable's render, which previously surfaced as a "Cannot update a
  // component (`Transitioner`) while rendering a different component" warning.
  const [query, setQueryState] = useState<TableQuery>(() => buildInitialQuery(initialState))

  // Mark the initial render so the post-commit effect below skips the first
  // call — otherwise the consumer would receive a callback echoing back the
  // `initialState` it just provided (and clobber URL state in the route).
  const hasMountedRef = useRef<boolean>(false)
  useEffect(() => {
    if (!hasMountedRef.current) {
      hasMountedRef.current = true
      return
    }
    onQueryChange?.(query)
    // We intentionally exclude `onQueryChange` from deps — it may not be
    // memoised by callers and we don't want to re-run on identity churn.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query])

  // ---- Search box (REQ-8) -------------------------------------------------
  // Uncontrolled input + debounced value -> push into the query when the
  // debounced value changes. `searchInput` is the raw keystroke buffer; the
  // debounce hook collapses rapid changes into one final value.
  const [searchInput, setSearchInput] = useState<string>(query.search ?? "")
  const debouncedSearch = useDebouncedValue(searchInput, DEBOUNCE_MS)

  // Track the last value we already committed to avoid re-firing on
  // rerenders that don't actually change the search.
  const lastCommittedSearch = useRef<string>(query.search ?? "")
  useEffect(() => {
    if (debouncedSearch === lastCommittedSearch.current) return
    lastCommittedSearch.current = debouncedSearch
    setQueryState((prev) => ({
      ...prev,
      page: 1, // reset to first page on search change
      search: debouncedSearch === "" ? undefined : debouncedSearch,
    }))
    // The post-commit `useEffect` above fires `onQueryChange` on the next
    // render — we don't call it from inside the setter (would be a side
    // effect inside what React expects to be a pure updater).
  }, [debouncedSearch])

  // ---- Filter row (REQ-9) -------------------------------------------------
  // Detect filterable columns via `meta.filterable`. The filter row is
  // rendered only if at least one column carries it.
  const filterableColumnIds = useMemo<string[]>(() => {
    const ids: string[] = []
    for (const col of columns as ColumnDef<TRow, unknown>[]) {
      const meta = col.meta as ColumnMetaShape | undefined
      if (meta?.filterable) {
        const id = (col as { id?: string }).id ?? (col as { accessorKey?: string }).accessorKey
        if (typeof id === "string") ids.push(id)
      }
    }
    return ids
  }, [columns])

  const hasFilterRow = filterableColumnIds.length > 0

  const [filterInputs, setFilterInputs] = useState<Record<string, string>>(() => {
    const seed: Record<string, string> = {}
    for (const id of filterableColumnIds) {
      const v = query.filters[id]
      if (typeof v === "string") seed[id] = v
    }
    return seed
  })
  const debouncedFilters = useDebouncedValue(filterInputs, DEBOUNCE_MS)
  const lastCommittedFilters = useRef<Record<string, string>>(query.filters)

  useEffect(() => {
    // Build the next filters map: drop empty strings so the wire URL omits
    // their `filter[<col>]` param entirely (REQ-9).
    const nextFilters: Record<string, string> = {}
    for (const [k, v] of Object.entries(debouncedFilters)) {
      if (typeof v === "string" && v.length > 0) nextFilters[k] = v
    }
    // Shallow-compare against the last-committed filters to skip no-op runs.
    const prev = lastCommittedFilters.current
    const prevKeys = Object.keys(prev)
    const nextKeys = Object.keys(nextFilters)
    if (prevKeys.length === nextKeys.length && prevKeys.every((k) => prev[k] === nextFilters[k])) {
      return
    }
    lastCommittedFilters.current = nextFilters
    setQueryState((p) => ({ ...p, page: 1, filters: nextFilters }))
    // The post-commit `useEffect` keyed on `query` fires `onQueryChange` after
    // commit — keep this updater pure.
  }, [debouncedFilters])

  // ---- Fetch (REQ-5 / REQ-6) ---------------------------------------------
  const composedKey = useMemo(() => [...queryKey, query] as readonly unknown[], [queryKey, query])
  const opts = dataTableQueryOptions<TRow>({ endpoint, query, queryKey: composedKey })
  // No `retry: 0` override here — `dataTableQueryOptions` now caps at 3 retries
  // (with react-query's default exponential backoff) and treats 401 as terminal.
  // The user-facing manual retry button (REQ-10) sits on top of those automatic
  // attempts, not in place of them.
  const result = useQuery({
    ...opts,
    queryKey: composedKey as unknown as string[],
  })

  // ---- Headless table ----------------------------------------------------
  const tableData = (result.data as Page<TRow> | undefined)?.items ?? []
  const sortingState = sortToSortingState(query.sort)

  const table = useReactTable<TRow>({
    data: tableData,
    columns: columns as ColumnDef<TRow, unknown>[],
    getCoreRowModel: getCoreRowModel(),
    manualPagination: true,
    manualSorting: true,
    manualFiltering: true,
    state: { sorting: sortingState },
  })

  // ---- Sort handler (REQ-7) ----------------------------------------------
  function onHeaderClick(columnId: string, canSort: boolean) {
    if (!canSort) return
    const current = query.sort
    let nextSort: string | undefined
    if (current === columnId) {
      // asc -> desc
      nextSort = `-${columnId}`
    } else if (current === `-${columnId}`) {
      // desc -> none
      nextSort = undefined
    } else {
      // any other column or none -> asc on this column (single-column invariant)
      nextSort = columnId
    }
    setQueryState({ ...query, page: 1, sort: nextSort })
  }

  // ---- Pagination (REQ-6) ------------------------------------------------
  const totalPages = (() => {
    const total = (result.data as Page<TRow> | undefined)?.total ?? 0
    if (total === 0) return 1
    return Math.max(1, Math.ceil(total / query.pageSize))
  })()
  const isFirstPage = query.page <= 1
  const isLastPage = query.page >= totalPages
  const isFetching = result.isFetching
  const prevDisabled = isFetching || isFirstPage
  const nextDisabled = isFetching || isLastPage

  function onPrev() {
    if (prevDisabled) return
    setQueryState({ ...query, page: query.page - 1 })
  }
  function onNext() {
    if (nextDisabled) return
    setQueryState({ ...query, page: query.page + 1 })
  }

  // ---- Render ------------------------------------------------------------
  const colCount = columns.length

  return (
    <Box>
      {/* Search box (REQ-8). */}
      <HStack mb={3}>
        <Input
          type="search"
          aria-label="Search"
          defaultValue={query.search ?? ""}
          onChange={(e) => setSearchInput((e.target as HTMLInputElement).value)}
          maxW="sm"
        />
      </HStack>

      <Table.Root>
        <Table.Header>
          <Table.Row>
            {table.getHeaderGroups().map((headerGroup) =>
              headerGroup.headers.map((header) => {
                const def = header.column.columnDef
                const canSort = def.enableSorting !== false
                const sortIndicator =
                  query.sort === header.column.id
                    ? " ▲"
                    : query.sort === `-${header.column.id}`
                      ? " ▼"
                      : ""
                return (
                  <Table.ColumnHeader
                    key={header.id}
                    onClick={canSort ? () => onHeaderClick(header.column.id, true) : undefined}
                    cursor={canSort ? "pointer" : "default"}
                    userSelect="none"
                  >
                    {header.isPlaceholder ? null : flexRender(def.header, header.getContext())}
                    {canSort && sortIndicator}
                  </Table.ColumnHeader>
                )
              }),
            )}
          </Table.Row>

          {hasFilterRow && (
            <Table.Row>
              {table.getAllLeafColumns().map((column) => {
                const meta = column.columnDef.meta as ColumnMetaShape | undefined
                if (meta?.filterable) {
                  return (
                    <Table.ColumnHeader key={`filter-${column.id}`}>
                      <Input
                        size="sm"
                        aria-label={`Filter ${column.id}`}
                        defaultValue={query.filters[column.id] ?? ""}
                        onChange={(e) =>
                          setFilterInputs((prev) => ({
                            ...prev,
                            [column.id]: (e.target as HTMLInputElement).value,
                          }))
                        }
                      />
                    </Table.ColumnHeader>
                  )
                }
                return <Table.ColumnHeader key={`filter-${column.id}`} />
              })}
            </Table.Row>
          )}
        </Table.Header>

        <Table.Body>
          {result.isLoading && (
            <Table.Row>
              <Table.Cell colSpan={colCount}>
                <Spinner aria-label="Loading table data" />
              </Table.Cell>
            </Table.Row>
          )}

          {!result.isLoading && result.isError && (
            <Table.Row>
              <Table.Cell colSpan={colCount}>
                <HStack>
                  <Text>Failed to load data.</Text>
                  <Button onClick={() => void result.refetch()}>Retry</Button>
                </HStack>
              </Table.Cell>
            </Table.Row>
          )}

          {!result.isLoading &&
            !result.isError &&
            result.data &&
            (result.data as Page<TRow>).items.length === 0 && (
              <Table.Row>
                <Table.Cell colSpan={colCount}>
                  <Text>No results.</Text>
                </Table.Cell>
              </Table.Row>
            )}

          {!result.isLoading &&
            !result.isError &&
            result.data &&
            (result.data as Page<TRow>).items.length > 0 &&
            table.getRowModel().rows.map((row) => (
              <Table.Row key={row.id}>
                {row.getVisibleCells().map((cell) => (
                  <Table.Cell key={cell.id}>
                    {flexRender(cell.column.columnDef.cell, cell.getContext())}
                  </Table.Cell>
                ))}
              </Table.Row>
            ))}
        </Table.Body>
      </Table.Root>

      {/* Pagination (REQ-6). */}
      <HStack mt={3} justify="space-between">
        <Text fontSize="sm" color="ui.text.secondary">
          Page {query.page} of {totalPages}
        </Text>
        <HStack>
          <Button
            onClick={onPrev}
            disabled={prevDisabled}
            aria-disabled={prevDisabled ? "true" : undefined}
          >
            Prev
          </Button>
          <Button
            onClick={onNext}
            disabled={nextDisabled}
            aria-disabled={nextDisabled ? "true" : undefined}
          >
            Next
          </Button>
        </HStack>
      </HStack>
    </Box>
  )
}
