import MediaTable from '../components/MediaTable'
import { Page } from '../components/ui'

/** Videos in libraries of the type "Other": neither movies nor TV shows. */
export default function OtherVideos() {
  return <Page title="Other videos"><MediaTable params={{ kind: 'other' }} /></Page>
}
