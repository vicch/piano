\version "2.24.3"

#(define title      "白桦林")
#(define title-font "")
#(define source     "")
#(define total-page 1)

\include "../../template/base.ly"

\score {
  \new PianoStaff <<
    \chords {
      % Introduction — mm. 1–4
      c2.:m9       | c2.:m9       | c2.:m9       | c2.:m9       |

      % Theme A — mm. 5–20
      c2.:m        | c2.:m9       | g2.:m        | g2.:m7/bf    |
      bf2.         | f2.:m7       | g2.:7.9-     | c2.:m9       |
      af2.:maj7    | af4.:maj7 af4:maj7 | g2.:7  | c2.:m        |
      c2.:m        | g2.:7/d      | g2.:7        | c2.:m9       |

      % Theme A, second statement — mm. 21–36
      c2.:m        | c2.:m9       | g2.:m        | g2.:m7/bf    |
      bf2.         | f2.:m7       | g2.:7.9-     | c2.:m9       |
      af2.:maj7    | af4.:maj7 af4:maj7 | g2.:7  | c2.:m        |
      c2.:m        | g2.:7/d      | g2.:7        | c2.:m9       |

      % Contrasting section — mm. 37–52
      c2.:m        | g2.:7        | af2.:maj7    | c2.:m        |
      c2.:m        | g2.:7/d      | g2.:7        | c2.:m        |
      c2.:m        | g2.:7        | af2.:maj7    | c2.:m        |
      c2.:m        | g2.:7/d      | g2.:7        | c2.:m9       |

      % Theme A, return — mm. 53–68
      c2.:m        | c2.:m9       | g2.:m        | g2.:m7/bf    |
      bf2.         | f2.:m7       | g2.:7.9-     | c2.:m9       |
      af2.:maj7    | af4.:maj7 af4:maj7 | g2.:7  | c2.:m        |
      c2.:m        | g2.:7/d      | g2.:7        | c2.:m9       |

      % Closing statement — mm. 69–76
      af2.:maj7    | af4.:maj7 af4:maj7 | g2.:7  | c2.:m        |
      c2.:m        | g2.:7/d      | g2.:7        | c2.:m9       |

      % Coda — mm. 77–80
      c2.:m9       | c2.:m9       | c2.:m        | c2.:m        |
    }

    \new Staff {
      \clef treble
      \key c \minor
      \time 3/4
      \tempo "Andante" 4 = 90

      % Introduction — mm. 1–4
      r4 c'8-1( d'8-2 c'8) r8 | r4 c'8( d'8 c'8) r8 | r4 c'8( d'8 c'8 <g c'>8) | \tempo "rit." 4 = 66 r4 c'8( bf8 \tempo 4 = 24 c'4\fermata) | \break

      % Theme A — mm. 5–20
      \tempo "A tempo" 4 = 83 <c' ef' g'>4.( f'8 g'4 | c''2 <ef' c''>4 | <g' bf' d''>4. c''8 d''8 c''8 | <d' g' bf'>2.) | \break
      <d' f'>4.( bf'8 <f' bf' d''>4 | <f' af' c''>4 bf'4 <f' af' c''>4 | <d' f' af'>4 <d' f' af'>4 <d' f' b'>4 | <c' ef' g'>2.) | \break
      <ef' af' c''>4( <f' af' d''>4 <g' c'' ef''>4 | \time 5/8 \tempo 4 = 88 <af' c'' ef''>4. <c'' ef'' g''>4 | \time 3/4 <b' d'' g''>4. ef''8 <g' c''>8 d''8 | <g' c'' ef''>2.) | \break
      <ef' g' c''>4.( c''8 <g' d''>8 ef''8 | <g' b' d''>4. d''8 b'4 | <d' g'>4 <f' b'>4 <f' b' d''>4 | <c' ef' g'>2.) | \break

      % Theme A, second statement — mm. 21–36
      <c' g'>4.( f'8 <c' g'>4 | c''2 <ef' c''>4 | <g' bf' d''>4. c''8 d''8 c''8 | <d' g' bf'>2.) | \break
      <d' f'>4.( bf'8 <f' bf' d''>4 | <f' af' c''>4 bf'4 <f' af' c''>4 | <d' f' af'>4 <d' f' af'>4 <d' f' b'>4 | <c' ef' g'>2.) | \break
      <ef' af' c''>4( <f' af' d''>4 <g' c'' ef''>4 | \time 5/8 <af' c'' ef''>4. <c'' ef'' g''>4 | \time 3/4 <b' d'' g''>4. ef''8 <g' c''>8 d''8 | <g' c'' ef''>2.) | \break
      <ef' g' c''>4.( c''8 <g' d''>8 ef''8 | <g' b' d''>4. d''8 b'4 | <d' g'>4 <f' b'>4 <f' b' d''>4 | <c' ef' g'>2.) | \break

      % Contrasting section — mm. 37–52
      \tempo "Più mosso, espressivo" 4 = 84 <g' c'' ef''>4.( <c'' ef'' g''>8 <b' d'' g''>8 <g' c'' ef''>8 | <g' b' d''>4. <b' d'' g''>8 <g' b' d''>8 <b' d'' g''>8 | <c'' ef'' af''>4. <c'' ef'' af''>8 <d'' f'' bf''>8 <c'' ef'' af''>8 | <c'' ef'' g''>2.) | \break
      <g' c'' ef''>4.( c''8 <g' d''>8 <g' c'' ef''>8 | <g' b' d''>4. <g' b' d''>8 <b' d'' g''>8 <g' b' d''>8 | <b' d'' g''>4 <g' b' d''>8 <d' g'>8 <b' d'' g''>8 <g' b' d''>8 | <g' c'' ef''>4. g'4.) | \break
      <g' c'' ef''>4.( <ef'' g'' c'''>8 <c'' ef'' g''>8 <ef'' g'' c'''>8 | <g' b' d''>4. <b' d'' g''>8 <g' b' d''>8 <b' d'' g''>8 | <c'' ef'' af''>4. <ef'' af'' c'''>4 <ef'' af'' c'''>8 | <c'' ef'' g''>2.) | \break
      <ef' g' c''>4.( c''8 <g' d''>8 ef''8 | <g' b' d''>4. d''8 b'4 | <d' g'>4 <f' b'>4 \tempo "rit." 4 = 29 <f' b' d''>4\fermata | \tempo "Dolce" 4 = 75 <c' ef' g'>2.) | \break

      % Theme A, return — mm. 53–68
      \tempo "A tempo" 4 = 83 <c' g'>4.( f'8 <c' g'>4 | c''2 <ef' c''>4 | <g' bf' d''>4. c''8 d''8 c''8 | <d' g' bf'>2.) | \break
      <d' f'>4.( bf'8 <f' bf' d''>4 | <f' af' c''>4 bf'4 <f' af' c''>4 | <d' f' af'>4 <d' f' af'>4 <d' f' b'>4 | <c' ef' g'>2.) | \break
      <ef' af' c''>4( <f' af' d''>4 <g' c'' ef''>4 | \time 5/8 <af' c'' ef''>4. <c'' ef'' g''>4 | \time 3/4 <b' d'' g''>4. ef''8 <g' c''>8 d''8 | <g' c'' ef''>2.) | \break
      <ef' g' c''>4.( c''8 <g' d''>8 ef''8 | <g' b' d''>4. d''8 b'4 | <d' g'>4 <f' b'>4 <f' b' d''>4 | <c' ef' g'>2.) | \break

      % Closing statement — mm. 69–76
      <ef' af' c''>4( <f' af' d''>4 <g' c'' ef''>4 | \time 5/8 <af' c'' ef''>4. <c'' ef'' g''>4 | \time 3/4 \tempo 4 = 86 <b' d'' g''>4. ef''8 <g' c''>8 d''8 | <g' c'' ef''>2.) | \break
      <ef' g' c''>4.( c''8 <g' d''>8 ef''8 | <g' b' d''>4. d''8 b'4 | \tempo "Ritardando" 4 = 65 <d' g'>4 <f' b'>4 \tempo 4 = 27 <f' b' d''>4\fermata | \tempo "Tranquillo" 4 = 78 <c' ef' g'>2.) | \break

      % Coda — mm. 77–80
      r4 c'8( d'8 c'8) r8 | \tempo "poco rit." 4 = 56 r4 c'8( d'8 c'8) r8 | \tempo 4 = 44 r2 c'4 | \tempo "Morendo" 4 = 24 <c' ef' g'>2.\fermata | \break
      \bar "|."
    }

    \new Dynamics {
      % Introduction — mm. 1–4
      s2.\p        | s2.          | s4 s2\<       | s4\! s2\>    |

      % Theme A — mm. 5–20
      s2.\mp       | s2.\<        | s4.\mf s4.\>  | s2.\mp       |
      s4. s4.\<    | s2.\mf       | s2.\>         | s2.\p        |
      s4\mp s2\<   | s4.\f s4     | s4. s4.\>     | s2.\p        |
      s4. s4.\<    | s2.\mf       | s2.\>         | s2.\p        |

      % Theme A, second statement — mm. 21–36
      s2.\mp       | s2.\<        | s4.\mf s4.\>  | s2.\mp       |
      s4. s4.\<    | s2.\mf       | s2.\>         | s2.\p        |
      s4\mp s2\<   | s4.\f s4     | s4. s4.\>     | s2.\p        |
      s4. s4.\<    | s2.\mf       | s2.\>         | s2.\mp       |

      % Contrasting section — mm. 37–52
      s4.\f s4.\<  | s2.\ff       | s2.           | s2.\>        |
      s4.\mp s4.\< | s2.\f        | s2.           | s2.\>        |
      s4.\mf s4.\< | s2.\ff       | s2.           | s2.\>        |
      s4.\mp s4.\< | s2.\mf       | s2\> s4\p     | s2.\pp       |

      % Theme A, return — mm. 53–68
      s2.\mp       | s2.\<        | s4.\mf s4.\>  | s2.\mp       |
      s4. s4.\<    | s2.\mf       | s2.\>         | s2.\p        |
      s4\mp s2\<   | s4.\f s4     | s4. s4.\>     | s2.\p        |
      s4. s4.\<    | s2.\mf       | s2.\>         | s2.\mp       |

      % Closing statement — mm. 69–76
      s4\mf s2\<   | s4.\f s4     | s4. s4.\>     | s2.\p        |
      s4. s4.\<    | s2.\mp       | s2\> s4\p     | s2.\pp       |

      % Coda — mm. 77–80
      s2.\pp       | s2.\>        | s2.\ppp       | s2.          |
    }

    \new Staff {
      \clef bass
      \key c \minor
      \time 3/4

      % Introduction — mm. 1–4
      c8-5\sustainOn g8-2 r4 r8 bf8 | <c g>8\sustainOff\sustainOn g8 r4 r8 bf8 | <c g>8\sustainOff\sustainOn g8 r2 | <c g>8\sustainOff\sustainOn g8 r2 |

      % Theme A — mm. 5–20
      c8\sustainOff\sustainOn g8 c'8 g8 c'8 c'8 | c8\sustainOff\sustainOn g8 c'8 d'8 c'8 c'8 | g,8\sustainOff\sustainOn g8 g8 bf8 d'8 bf8 | bf,8\sustainOff\sustainOn f8 g8 f8 d8 f8 |
      bf,8\sustainOff\sustainOn f8 d8 f8 bf8 f8 | f,8\sustainOff\sustainOn f8 c'8 f8 c'8 f8 | g,8\sustainOff\sustainOn d8 g8 d8 g8 d8 | c8\sustainOff\sustainOn g8 c'8 d'8 c'8 g8 |
      <af, c'>8\sustainOff\sustainOn ef8 c'8 c'8 c'8 ef8 | \time 5/8 c'8 ef8 c'8 c'8 ef8 | \time 3/4 g,8\sustainOff\sustainOn g8 g8 d'8 g8 d'8 | c8\sustainOff\sustainOn c'8 ef'8 \clef treble g'8 ef'8 c'8 |
      \clef bass c8\sustainOff\sustainOn g8 c'8 g8 c'8 g8 | d8\sustainOff\sustainOn f8 g8 d'8 d8 f8 | g,8\sustainOff\sustainOn d8 g8 d8 g8 d8 | c8\sustainOff\sustainOn g8 c'8 d'8 c'8 bf8 |

      % Theme A, second statement — mm. 21–36
      c8\sustainOff\sustainOn g8 c'8 g8 c'8 c'8 | c8\sustainOff\sustainOn g8 c'8 d'8 c'8 c'8 | g,8\sustainOff\sustainOn g8 g8 bf8 d'8 bf8 | bf,8\sustainOff\sustainOn f8 g8 f8 d8 f8 |
      bf,8\sustainOff\sustainOn f8 d8 f8 bf8 f8 | f,8\sustainOff\sustainOn f8 c'8 f8 c'8 f8 | g,8\sustainOff\sustainOn d8 g8 d8 g8 d8 | c8\sustainOff\sustainOn g8 c'8 d'8 c'8 g8 |
      <af, c'>8\sustainOff\sustainOn ef8 c'8 c'8 c'8 ef8 | \time 5/8 c'8 ef8 c'8 c'8 ef8 | \time 3/4 g,8\sustainOff\sustainOn g8 g8 d'8 g8 d'8 | c8\sustainOff\sustainOn c'8 ef'8 \clef treble g'8 ef'8 c'8 |
      \clef bass c8\sustainOff\sustainOn g8 c'8 g8 c'8 g8 | d8\sustainOff\sustainOn f8 g8 d'8 d8 f8 | g,8\sustainOff\sustainOn d8 g8 d8 g8 d8 | c8\sustainOff\sustainOn g8 c'8 d'8 c'8 bf8 |

      % Contrasting section — mm. 37–52
      <c c'>8\sustainOff\sustainOn g8 c'8 g8 c'8 c'8 | g,8\sustainOff\sustainOn f8 g8 d'8 g8 d'8 | af,8\sustainOff\sustainOn ef8 c'8 ef8 c'8 ef8 | c8\sustainOff\sustainOn c'8 ef'8 \clef treble g'8 ef'8 c'8 |
      \clef bass c8\sustainOff\sustainOn g8 c'8 g8 c'8 g8 | d8\sustainOff\sustainOn f8 g8 d'8 g8 d'8 | g,8\sustainOff\sustainOn f8 g8 d8 g8 d'8 | c8\sustainOff\sustainOn g8 c'8 g8 c'8 c'8 |
      <c c'>8\sustainOff\sustainOn g8 c'8 g8 c'8 c'8 | g,8\sustainOff\sustainOn f8 g8 d'8 g8 d'8 | af,8\sustainOff\sustainOn ef8 c'8 ef8 c'8 ef8 | c8\sustainOff\sustainOn c'8 ef'8 \clef treble g'8 ef'8 c'8 |
      \clef bass c8\sustainOff\sustainOn g8 c'8 g8 c'8 g8 | d8\sustainOff\sustainOn f8 g8 d'8 d8 f8 | g,8\sustainOff\sustainOn d8 g8 d8 g4\fermata | c8\sustainOff\sustainOn g8 c'8 d'8 c'8 bf8 |

      % Theme A, return — mm. 53–68
      c8\sustainOff\sustainOn g8 c'8 g8 c'8 c'8 | c8\sustainOff\sustainOn g8 c'8 d'8 c'8 c'8 | g,8\sustainOff\sustainOn g8 g8 bf8 d'8 bf8 | bf,8\sustainOff\sustainOn f8 g8 f8 d8 f8 |
      bf,8\sustainOff\sustainOn f8 d8 f8 bf8 f8 | f,8\sustainOff\sustainOn f8 c'8 f8 c'8 f8 | g,8\sustainOff\sustainOn d8 g8 d8 g8 d8 | c8\sustainOff\sustainOn g8 c'8 d'8 c'8 g8 |
      <af, c'>8\sustainOff\sustainOn ef8 c'8 c'8 c'8 ef8 | \time 5/8 c'8 ef8 c'8 c'8 ef8 | \time 3/4 g,8\sustainOff\sustainOn g8 g8 d'8 g8 d'8 | c8\sustainOff\sustainOn c'8 ef'8 \clef treble g'8 ef'8 c'8 |
      \clef bass c8\sustainOff\sustainOn g8 c'8 g8 c'8 g8 | d8\sustainOff\sustainOn f8 g8 d'8 d8 f8 | g,8\sustainOff\sustainOn d8 g8 d8 g8 d8 | c8\sustainOff\sustainOn g8 c'8 d'8 c'8 g8 |

      % Closing statement — mm. 69–76
      <af, c'>8\sustainOff\sustainOn ef8 c'8 c'8 c'8 ef8 | \time 5/8 c'8 ef8 c'8 c'8 ef8 | \time 3/4 g,8\sustainOff\sustainOn g8 g8 d'8 g8 d'8 | c8\sustainOff\sustainOn c'8 ef'8 \clef treble g'8 ef'8 c'8 |
      \clef bass c8\sustainOff\sustainOn g8 c'8 g8 c'8 g8 | d8\sustainOff\sustainOn f8 g8 d'8 d8 f8 | g,8\sustainOff\sustainOn d8 g8 d8 g4\fermata | c8\sustainOff\sustainOn g8 c'8 d'8 c'8 bf8 |

      % Coda — mm. 77–80
      <c g>8\sustainOff\sustainOn g8 r4 r8 g8 | <c g>8\sustainOff\sustainOn g8 r4 r8 bf8 | <c g>4\sustainOff\sustainOn g4 r4 | <c g c'>2.\fermata\sustainOff\sustainOn |
      <> \sustainOff
      \bar "|."
    }
  >>
  \layout {}
  \midi {}
}

