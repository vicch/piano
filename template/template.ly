\version "2.24.3"

#(define title      "")
#(define title-font "")
#(define source     "")
#(define total-page 1)

\include "../../template/base.ly"

\score {
  \new PianoStaff <<
    \chords {
    }
    \new Staff {
      \clef treble
      \key c \major
      \time 3/4
    }
    \new Dynamics {
    }
    \new Staff {
      \clef bass
      \key c \major
      \time 3/4
    }
  >>
  \layout {}
  \midi {}
}
