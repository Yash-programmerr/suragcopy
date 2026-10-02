import { SearchInput } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { STATUS_FILTER_OPTIONS, type StatusFilter } from "@/features/investigations/data/status-options";
import { SORT_OPTIONS, type SortKey } from "@/features/investigations/utils/filter-sort";

export function InvestigationsToolbar({
  query,
  onQueryChange,
  status,
  onStatusChange,
  sort,
  onSortChange,
}: {
  query: string;
  onQueryChange: (value: string) => void;
  status: StatusFilter;
  onStatusChange: (value: StatusFilter) => void;
  sort: SortKey;
  onSortChange: (value: SortKey) => void;
}) {
  return (
    <div className="mb-5 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
      <SearchInput
        label="Search investigations"
        placeholder="Search by title, query, area or sensor"
        value={query}
        onValueChange={onQueryChange}
        className="sm:max-w-sm sm:flex-1"
      />
      <div className="flex gap-3">
        <Select
          aria-label="Filter by status"
          value={status}
          onValueChange={(v) => onStatusChange(v as StatusFilter)}
          options={STATUS_FILTER_OPTIONS}
          className="flex-1 sm:w-40 sm:flex-none"
        />
        <Select
          aria-label="Sort investigations"
          value={sort}
          onValueChange={(v) => onSortChange(v as SortKey)}
          options={SORT_OPTIONS}
          className="flex-1 sm:w-44 sm:flex-none"
        />
      </div>
    </div>
  );
}
