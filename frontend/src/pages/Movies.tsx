import MediaTable from '../components/MediaTable'
import { Page } from '../components/ui'

export default function Movies() {
  return <Page title="Movies"><MediaTable params={{ kind: 'movies' }} /></Page>
}
