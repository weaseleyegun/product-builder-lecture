// 영상 검색은 통과했지만 확인해 보니 곡·가수가 틀린 매칭(수동 점검 결과). extend_songs/extend_years 가 이 쌍은 쓰지 않는다. 형식: "가수 | 곡명" (yt-cache 키와 같다)
export const SKIP_PAIRS = new Set([
    '세븐 | 니가 필요해',                     // 7th Street(세븐 스트릿) 영상
    '지코 | Crazy',                           // Danny Zico 영상
    '스트레이 키즈 | Stray Kids',             // 곡명이 아니라 그룹명
    '드렁큰 타이거 | Feel Good',              // 'Feel Good Music' 영상
    '선미 | When We Disco',                   // 박진영 곡(선미는 듀엣 참여)
    '터보 | White Love',                      // 김종국(ft. Mikey Turbo) 영상
    '트와이스 | Ooh-Ahh',                     // 정식 곡명은 'Like OOH-AHH'
    '아이유 | Festa',                         // 공연 영상
    '진 | Abyss',                             // 팬 업로드
    'Bear McCreary | Brothers',               // 'Huldra Brothers' 영상
    'Bear McCreary | God of War',             // Hozier 곡 영상
    'HOYO-MiX | Inazuma',                     // 'Duel in the Mist' 영상
    "Hans Zimmer | He's a Pirate",            // 리믹스(vs Dimitri Vegas)
    'Yoko Shimomura | Vector to the Heavens', // 피아노 듀오 연주 영상
    '빅뱅 | Bad Boy',                         // 엠카 퍼포먼스 영상
    'H.O.T. | 위너',                          // 그룹 위너 영상
    '태양 | Pray',                            // 정식 곡명은 'Prayer'
    '브라운아이드걸스 | L.O.V.E',             // 'Love Action' 영상
]);
