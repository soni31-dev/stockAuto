import { Link } from 'react-router-dom'
import PositionsTable from '@/components/positions/PositionsTable'
import UpcomingEventsPanel from '@/components/events/UpcomingEventsPanel'
import { useEvents } from '@/hooks/useEvents'

export default function Dashboard() {
  const { events, isLoading, error, refetch } = useEvents()

  return (
    <div className="p-6 space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold">Dashboard</h1>
        <Link
          to="/accounts"
          className="text-sm text-primary hover:underline"
        >
          Manage Accounts
        </Link>
      </div>
      <PositionsTable />
      <UpcomingEventsPanel events={events} isLoading={isLoading} error={error} onRefetch={refetch} />
    </div>
  )
}
