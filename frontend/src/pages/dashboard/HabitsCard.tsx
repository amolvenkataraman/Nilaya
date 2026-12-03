// Home › Habits: today's due habits with one-tap check-ins (the Habits app's own query and rows).
import { Link } from 'react-router'
import { CardCount, CardLink, QueryView, SkeletonRows } from '../../components/ui'
import { useToday } from '../habits/api'
import { HabitRow } from '../habits/HabitRow'
import { DashCard } from './DashCard'

export function HabitsCard() {
  const today = useToday()
  return (
    <DashCard
      title="Habits"
      icon="repeat"
      titleId="habits-card-h"
      actions={
        <>
          {today.data && today.data.total > 0 && (
            <CardCount>
              {today.data.done}/{today.data.total}
            </CardCount>
          )}
          <span className="flex-1" />
          <CardLink to="/habits">Habits</CardLink>
        </>
      }
    >
      <div className="grid gap-px p-1">
        <QueryView query={today} skeleton={<SkeletonRows rows={3} avatar />}>
          {(t) => {
            const rows = t.habits.filter((r) => r.due && !r.habit.paused)
            if (rows.length) return rows.map((r) => <HabitRow key={r.habit.id} row={r} compact />)
            return (
              <div className="p-4 text-center text-sm text-muted">
                {t.habits.length ? (
                  'Nothing scheduled today.'
                ) : (
                  <>
                    No habits yet. <Link to="/habits?new=1">Start one</Link>
                  </>
                )}
              </div>
            )
          }}
        </QueryView>
      </div>
    </DashCard>
  )
}
