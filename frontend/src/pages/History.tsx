import { Page } from '../components/ui'
import { JobList } from './Queue'

export default function History() {
  return <Page title="History"><JobList url="/api/history" mode="history" /></Page>
}
