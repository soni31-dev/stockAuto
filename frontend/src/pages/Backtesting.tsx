import BacktestForm from '@/components/backtest/BacktestForm'
import BacktestResults from '@/components/backtest/BacktestResults'
import BacktestJobList from '@/components/backtest/BacktestJobList'
import { useBacktest } from '@/hooks/useBacktest'

export default function Backtesting() {
  const {
    jobs,
    selectedJob,
    isLoading,
    isSubmitting,
    submitJob,
    selectJob,
    deleteJob,
  } = useBacktest()

  return (
    <div className="p-6">
      <h1 className="text-2xl font-bold mb-6">Backtesting</h1>
      <div className="grid grid-cols-[350px_1fr] gap-6">
        {/* Left Panel: Job Config */}
        <div>
          <BacktestForm isSubmitting={isSubmitting} onSubmit={submitJob} />
        </div>

        {/* Right Panel: Results + Job List */}
        <div className="space-y-4">
          <BacktestResults job={selectedJob} />
          <BacktestJobList
            jobs={jobs}
            isLoading={isLoading}
            selectedJobId={selectedJob?.id ?? null}
            onSelect={selectJob}
            onDelete={deleteJob}
          />
        </div>
      </div>
    </div>
  )
}
