import { Link } from 'react-router-dom'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'

export default function Dashboard() {
  return (
    <div className="p-6">
      <h1 className="text-2xl font-bold mb-6">Dashboard</h1>
      <Card className="max-w-md bg-card border-border">
        <CardHeader>
          <CardTitle className="text-lg">Trading Dashboard</CardTitle>
        </CardHeader>
        <CardContent>
          <p className="text-muted-foreground mb-4">
            Full dashboard coming in Epic 14.
          </p>
          <Link
            to="/accounts"
            className="text-primary hover:underline"
          >
            Manage Accounts →
          </Link>
        </CardContent>
      </Card>
    </div>
  )
}
