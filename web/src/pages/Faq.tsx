import { Link } from 'react-router'

import { ChevronDownIcon } from '../components/icons'
import { PoolBand } from '../components/PoolMotif'
import { ExternalLink } from './ExternalLink'
import { PublicFooter, PublicNav } from './PublicNav'
import { SOURCES } from './sources'
import './Explainer.css'
import './PublicNav.css'

type Question = { question: string; answer: string; link?: { label: string; href: string } }

const GROUPS: { title: string; questions: Question[] }[] = [
  {
    title: 'The draw',
    questions: [
      {
        question: 'Is someone at the start, middle or end of the list more likely to win?',
        answer: 'No. Every entry has exactly the same chance. Each pick is one random choice among all the entries still in the bowl, like drawing a ticket from a well-mixed bowl, so where an entry sat in the list makes no difference.',
      },
      {
        question: 'Could the organiser keep drawing until they like the result?',
        answer: 'Not without everyone seeing. Only the event’s owner can void (cancel) a batch, and they must give a reason; replacing a winner needs a reason too. Every voided batch, its winners and every replacement stay on the public record, and a new draw must use a later random number. A batch waiting for its number can be voided only before that number comes out.',
      },
      {
        question: 'Someone isn’t there. Who gets the prize?',
        answer: 'The next reserve in the locked-in order. Nobody picks the replacement, and every redraw is recorded on the public record with its reason. If the reserves run out, the batch is voided on the record and drawn again with a new random number.',
      },
      {
        question: 'Can someone win more than once?',
        answer: 'Not in the same round: an entry can win once per round. Winners of earlier rounds are left out by default. The organiser can let them back in for a round, and that choice is locked in with the draw, so it’s on the public record too.',
      },
      {
        question: 'What if the random number service is down?',
        answer: 'If drand stays unreachable for about 2 minutes, the batch is voided and locked in again against a later number. Glassbowl never makes up a random number of its own.',
      },
      {
        question: 'Can anyone know the winners in advance?',
        answer: 'No. Until the public random number comes out, a few seconds after the batch is locked in, the winners can’t be worked out. Once it’s out they’re fixed, and anyone can work them out from the public record, even before they appear on screen.',
      },
    ],
  },
  {
    title: 'Checking a draw',
    questions: [
      {
        question: 'Where does the random number come from?',
        answer: 'From drand, a public randomness service run by the League of Entropy, a group of independent universities and companies. It publishes a new number every 3 seconds, each one signed so anyone can check it’s genuine. No single member can predict or change it, and neither can we.',
        link: { label: 'Visit drand', href: SOURCES.drand },
      },
      {
        question: 'How do I check a draw?',
        answer: 'Scan the QR code on the projector, or open the event’s public record, and press “Check every batch on this device”. Your phone re-runs every draw and compares it with the winners that were announced. If anything differs, it says exactly where.',
      },
      {
        question: 'Do I have to trust Glassbowl’s own checker?',
        answer: 'No. Your phone gets each random number from drand’s servers and checks drand’s signature on it. If drand can’t be reached, it checks the signed copy in the record instead, which we can’t forge. All the code is public, and you can download the event’s full record and check it on your own computer with our command-line checker.',
        link: { label: 'See the code on GitHub', href: SOURCES.repo },
      },
      {
        question: 'Could Glassbowl rewrite the whole record afterwards?',
        answer: 'Not without it showing. Each entry in the record is chained to the one before, so changing anything changes every fingerprint after it. The projector and the public record show the latest fingerprint during the event, and a check shows the record’s latest fingerprint too: compare the two.',
      },
      {
        question: 'Does checking a draw cost anything?',
        answer: 'Never. Anyone can check any draw, on every plan, free.',
      },
    ],
  },
]

/** Screens 11.1 and 11.2: short answers about the draw, as two groups of questions that open in
 * place, the first of each open. Public, and needs no server. */
export function Faq() {
  return (
    <div className="explainer">
      <PublicNav />
      <main className="explainer__main">
        <header className="explainer__hero">
          <p className="explainer__eyebrow">FAQ</p>
          <h1 className="explainer__headline">Questions about the draw</h1>
          <p className="explainer__lead">Short answers to what people ask before they trust a raffle.</p>
          <p className="explainer__hero-link">
            <Link to="/how-it-works">Read how the draw works →</Link>
          </p>
        </header>
        {GROUPS.map((group) => (
          <section key={group.title} className="faq-group" aria-labelledby={slug(group.title)}>
            <h2 id={slug(group.title)} className="faq-group__title">
              {group.title}
            </h2>
            {group.questions.map(({ question, answer, link }, i) => (
              <details key={question} className="explainer-card faq-item" open={i === 0}>
                <summary>
                  <ChevronDownIcon size={20} />
                  <span className="explainer-card__title">{question}</span>
                </summary>
                <div className="faq-item__answer">
                  <p>{answer}</p>
                  {link && (
                    <p>
                      <ExternalLink href={link.href}>{link.label}</ExternalLink>
                    </p>
                  )}
                </div>
              </details>
            ))}
          </section>
        ))}
        <p className="explainer__next">
          <span>Want the whole method?</span> <Link to="/how-it-works">Read how it works →</Link>
        </p>
      </main>
      <PoolBand className="explainer__pool" />
      <PublicFooter />
    </div>
  )
}

const slug = (title: string) => `faq-${title.toLowerCase().replaceAll(' ', '-')}`
