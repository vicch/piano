\version "2.24.3"

#(define title      "Minuet in G")
#(define title-font "")
#(define source     "A First Book of Classical Music")
#(define total-page 1)

\include "../../template/base.ly"

\score {
  \new PianoStaff <<
    \chords {}
    \new Staff {
      \language "english"
      \clef treble
      \key g \major
      \time 3/4
      \tempo "Andantino"

      \partial 4 b'8.^2[ c''16] |

      \repeat volta 2 {
        d''8.[ cs''16] d''8.[ cs''16] d''8.[ cs''16] | d''2 e''8.[ b'16] | c''2 d''8.[ a'16]               | b'4 r4 g'8.^2[ a'16] | \break
        b'8.[ as'16] b'8.[ as'16] b'8.[ as'16]       | b'2 a'!8^5[ g'8]  | g'8[ fs'8] fs'8[ a'8] g'8[ e'8] |
        
      } \alternative {
        { d'4 r4 b'8.[ c''16]  | }
        { d'4 r4 d''8^1[ g''8] | \break }
      }
      
      \repeat volta 2 {
        g''4 fs''4 g''4                        | a''2 g''16([ fs''16 e''16 d''16] | c''4^3) b'4 e''8.[ c''16] | b'4 a'8 r8 g'8.[ a'16] | \break
        b'8.[ as'16] b'8.[ as'16] b'8.[ as'16] | b'2 c''8.[ gs'16]                | a'2 b'8.^5[ fs'16]        |
      } \alternative {
        { g'4 r4 d''8[ g''8] | }
        { \partial 2 g'4 r4 | \bar "|." }
      }
    }
    \new Dynamics {
      s4\mp
    }
    \new Staff {
      \clef bass
      \key g \major
      \time 3/4

      r4 |

      \repeat volta 2 {
        g,4 b,4 d4  | g4 g,4 r4  | d4 d,4 r4 | g,4 g,,4 r4 |
        g,4 b,4 ds4 | e4 fs?4 g4 | a4 r4 a4  |
      } \alternative {
        { d4 d'4 r4 | }
        { d4 d'4 r4 | }
      }
      
      \repeat volta 2 {
        b4 a4 g4   | fs4 d4 fs4 | g2 c4     | d4 r4 r4 |
        g,4 b,4 d4 | g4 f!4 e4~ | e4 ef4 d4 |
      } \alternative {
        { g,4( g4) r4 | }
        { g,4( g8) r8 | }
      }
    }
  >>
  \layout {}
  \midi {}
}