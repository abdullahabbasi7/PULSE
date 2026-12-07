// M6 · Fleet Telemetry & Route Optimisation — owner: Atiqa Jabeen
import { useSearchParams } from 'react-router-dom'
import { useAuth } from '../../auth/AuthProvider.jsx'
import { PageHeader, Tabs } from '../../components/ui/index.js'
import { PHOTOS } from '../../components/EventPhotos.jsx'
import { useApi } from '../../lib/useApi.js'
import { todayIn } from '../../lib/format.js'
import { DriverView } from './DriverView.jsx'
import { FleetTab } from './FleetTab.jsx'
import { LiveTab } from './LiveTab.jsx'
import { PlanTab } from './PlanTab.jsx'
import { TripsTab } from './TripsTab.jsx'

function ManagerView({ tz }) {
  const [params, setParams] = useSearchParams()
  const tab = params.get('tab') || 'live'
  const today = todayIn(tz)
  const vehicles = useApi('/fleet/vehicles')
  const places = useApi('/fleet/places')
  const drivers = useApi('/fleet/drivers')
  const go = (id) => setParams({ tab: id }, { replace: true })

  return (
    <>
      <Tabs
        value={tab}
        onChange={go}
        tabs={[
          { id: 'live', label: 'Live map', icon: 'pin' },
          { id: 'trips', label: 'Trips', icon: 'truck' },
          { id: 'plan', label: 'AI route planner', icon: 'sparkle' },
          { id: 'fleet', label: 'Vehicles & places', icon: 'settings', count: vehicles.data?.length },
        ]}
      />
      {tab === 'live' && <LiveTab tz={tz} />}
      {tab === 'trips' && <TripsTab tz={tz} today={today} vehicles={vehicles} places={places} drivers={drivers} />}
      {tab === 'plan' && <PlanTab tz={tz} today={today} vehicles={vehicles} places={places} drivers={drivers} onApproved={() => go('trips')} />}
      {tab === 'fleet' && <FleetTab vehicles={vehicles} places={places} drivers={drivers} />}
    </>
  )
}

export function FleetPage() {
  const { user, company } = useAuth()
  const tz = company?.timezone || 'Asia/Karachi'
  const driver = user.role === 'driver'
  return (
    <>
      <PageHeader
        context="M6 · Fleet"
        photos={[PHOTOS.hallTables, PHOTOS.gazeboDay, PHOTOS.hallNight]}
        title={driver ? 'My trips' : 'Fleet & Routes'}
        description={
          driver
            ? 'Your next stop, directions and the buttons to record each delivery. Turn on location sharing while you drive.'
            : 'See every van on the map, know when it will arrive, and let the planner work out the day’s routes.'
        }
      />
      {driver ? <DriverView tz={tz} /> : <ManagerView tz={tz} />}
    </>
  )
}
