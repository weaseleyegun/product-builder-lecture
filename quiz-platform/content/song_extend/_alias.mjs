// 한국 가수 이름 → YouTube 공식 영상 제목에 주로 쓰이는 영문 표기(검색어와 가수명 확인에 함께 쓴다).
export const ALIAS = {
    소녀시대: "Girls' Generation", 원더걸스: 'Wonder Girls', 카라: 'KARA', '2NE1': '2NE1', 브라운아이드걸스: 'Brown Eyed Girls', 시스타: 'SISTAR', 포미닛: '4MINUTE',
    티아라: 'T-ARA', 걸스데이: "Girl's Day", 에이핑크: 'Apink', AOA: 'AOA', EXID: 'EXID', 마마무: 'MAMAMOO', 여자친구: 'GFRIEND', 러블리즈: 'Lovelyz',
    오마이걸: 'OH MY GIRL', 트와이스: 'TWICE', 블랙핑크: 'BLACKPINK', 레드벨벳: 'Red Velvet', 아이즈원: 'IZ*ONE', 있지: 'ITZY', '(여자)아이들': '(G)I-DLE',
    에스파: 'aespa', 아이브: 'IVE', 르세라핌: 'LE SSERAFIM', 뉴진스: 'NewJeans', 스테이씨: 'STAYC', 엔믹스: 'NMIXX', 프로미스나인: 'fromis_9', 키스오브라이프: 'KISS OF LIFE',
    방탄소년단: 'BTS', 엑소: 'EXO', 세븐틴: 'SEVENTEEN', '스트레이 키즈': 'Stray Kids', 투모로우바이투게더: 'TXT', 엔하이픈: 'ENHYPEN', 에이티즈: 'ATEEZ',
    몬스타엑스: 'MONSTA X', 갓세븐: 'GOT7', 빅뱅: 'BIGBANG', 샤이니: 'SHINee', 슈퍼주니어: 'Super Junior', '2PM': '2PM', 인피니트: 'INFINITE', 비투비: 'BTOB',
    위너: 'WINNER', 아이콘: 'iKON', 데이식스: 'DAY6', 동방신기: 'TVXQ', 워너원: 'Wanna One', 'NCT 127': 'NCT 127', 'NCT DREAM': 'NCT DREAM', 제로베이스원: 'ZEROBASEONE',
    라이즈: 'RIIZE', 보이넥스트도어: 'BOYNEXTDOOR', 트레저: 'TREASURE', 펜타곤: 'PENTAGON', 아스트로: 'ASTRO', 비스트: 'BEAST', 아일릿: 'ILLIT',
    아이유: 'IU', 태연: 'TAEYEON', 선미: 'SUNMI', 화사: 'Hwasa', 청하: 'CHUNGHA', 지드래곤: 'G-DRAGON', 싸이: 'PSY', 헤이즈: 'Heize', 지코: 'ZICO', 크러쉬: 'Crush',
    자이언티: 'Zion.T', 악뮤: 'AKMU', 악동뮤지션: 'AKMU', 이하이: 'LEE HI', 볼빨간사춘기: 'BOL4', 로이킴: 'Roy Kim', '10cm': '10CM', 버스커버스커: 'Busker Busker',
    임영웅: 'Lim Young Woong', 비비: 'BIBI', 이무진: 'Lee Mujin', 영탁: 'Young Tak', 폴킴: 'Paul Kim', 백예린: 'Yerin Baek', 박재범: 'Jay Park', 제시: 'Jessi',
    에릭남: 'Eric Nam', 혁오: 'HYUKOH', 잔나비: 'JANNABI', 카더가든: 'Car, the garden', 장범준: 'Jang Beom June', 거미: 'Gummy', 린: 'LYn', 박효신: 'Park Hyo Shin',
    성시경: 'Sung Si Kyung', 김범수: 'Kim Bum Soo', 임재범: 'Yim Jae Beom', 나얼: 'Naul', 윤하: 'Younha', 에일리: 'Ailee', 소유: 'SOYOU', 효린: 'HYOLYN',
};

// 2차: 가요·솔로·밴드·트로트 (영문 표기)
Object.assign(ALIAS, {
    보아: 'BoA', 비: 'Rain', 쿨: 'COOL', 신화: 'Shinhwa', 'g.o.d': 'god', god: 'god', SG워너비: 'SG WANNABE', 휘성: 'Wheesung', 브라운아이즈: 'Brown Eyes', 이효리: 'Lee Hyori',
    에픽하이: 'Epik High', '드렁큰 타이거': 'Drunken Tiger', 리쌍: 'Leessang', 버즈: 'Buzz', SS501: 'SS501', FT아일랜드: 'FTISLAND', 씨엔블루: 'CNBLUE', '2AM': '2AM',
    다비치: 'Davichi', 이승기: 'Lee Seung Gi', 이소라: 'Lee Sora', 이문세: 'Lee Moon Sae', 바비킴: 'Bobby Kim', MC몽: 'MC Mong', 세븐: 'SE7EN', 이적: 'Lee Juck',
    이승철: 'Lee Seung Chul', 조성모: 'Jo Sung Mo', 김종국: 'Kim Jong Kook', 터보: 'Turbo', SES: 'S.E.S.', 'S.E.S.': 'S.E.S.', 핑클: 'Fin.K.L', 빅마마: 'Big Mama',
    바이브: 'VIBE', 에이트: '8Eight', '플라이 투 더 스카이': 'Fly to the Sky', '다이나믹 듀오': 'Dynamic Duo', 'MC 스나이퍼': 'MC Sniper', 이정현: 'Lee Jung Hyun',
    윤도현: 'Yoon Do Hyun', 럼블피쉬: 'Rumble Fish', 옥주현: 'Ock Joo Hyun', '서태지와 아이들': 'Seo Taiji and Boys', 서태지: 'Seo Taiji', 김건모: 'Kim Gun Mo',
    'H.O.T.': 'H.O.T.', 젝스키스: 'SECHSKIES', 룰라: 'Lula', 노이즈: 'Noise', 클론: 'CLON', 신승훈: 'Shin Seung Hun', 이승환: 'Lee Seung Hwan', 조용필: 'Cho Yong Pil',
    김광석: 'Kim Kwang Seok', 김현식: 'Kim Hyun Sik', 유재하: 'Yoo Jae Ha', 들국화: 'Deulgukhwa', '015B': '015B', 이선희: 'Lee Sun Hee', 이상은: 'Lee Sang Eun',
    이은미: 'Lee Eun Mi', 박정현: 'Lena Park', 양수경: 'Yang Soo Kyung', 김원준: 'Kim Won Jun', 박진영: 'J.Y. Park', 유승준: 'Steve Yoo', 김정민: 'Kim Jung Min',
    윤종신: 'Yoon Jong Shin', 조관우: 'Jo Gwan Woo', 최진영: 'Choi Jin Young', 이현우: 'Lee Hyun Woo', 김경호: 'Kim Kyung Ho', 푸른하늘: 'Blue Sky', 양파: 'Yangpa',
    애즈원: 'As One', 이정: 'Lee Jung', 베이비복스: 'Baby V.O.X', 디바: 'DIVA', 투투: 'TOTO', 영턱스클럽: 'Young Turks Club', 원타임: '1TYM', 지오디: 'god',
    멜로망스: 'MeloMance', 정승환: 'Jung Seung Hwan', 김연우: 'Kim Yeon Woo', 이수: 'Lee Soo', 이홍기: 'Lee Hong Ki', 벤: 'Ben', 케이윌: 'K.will', 정준일: 'Jung Joon Il',
    장혜진: 'Jang Hye Jin', 한동근: 'Han Dong Geun', 임창정: 'Im Chang Jung', 김조한: 'Kim Jo Han', 테이: 'Tei', 박완규: 'Park Wan Kyu', 토이: 'Toy',
    나훈아: 'Na Hoon Ah', 남진: 'Nam Jin', 이미자: 'Lee Mi Ja', 김연자: 'Kim Yeon Ja', 송대관: 'Song Dae Gwan', 태진아: 'Tae Jin Ah', 설운도: 'Seol Un Do', 주현미: 'Joo Hyun Mi',
    장윤정: 'Jang Yoon Jung', 박현빈: 'Park Hyun Bin', 홍진영: 'Hong Jin Young', 송가인: 'Song Ga In', 이찬원: 'Lee Chan Won', 김호중: 'Kim Ho Joong', 양희은: 'Yang Hee Eun',
    조덕배: 'Cho Deok Bae', 봄여름가을겨울: 'Bom Yeoreum Gaeul Gyeoul', 김수철: 'Kim Soo Chul', YB: 'YB', 체리필터: 'Cherry Filter', 자우림: 'Jaurim', 노브레인: 'No Brain',
    크라잉넛: 'Crying Nut', 김동률: 'Kim Dong Ryul', 코요태: 'Koyote', 에프엑스: 'f(x)', 'f(x)': 'f(x)', 씨스타: 'SISTAR', 이센스: 'Easy Sense', 이은하: 'Lee Eun Ha', 플라워: 'Flower',
    변진섭: 'Byun Jin Sub', 최진희: 'Choi Jin Hee', 소방차: 'Sobangcha', 김완선: 'Kim Wan Sun', 박남정: 'Park Nam Jung', 부활: 'Boohwal', '시인과 촌장': 'Poet and the Village Head',
    송골매: 'Songolmae', 산울림: 'Sanulrim', 해바라기: 'Haebaragi', 이장희: 'Lee Jang Hee', 김추자: 'Kim Choo Ja', 패티김: 'Patti Kim', 혜은이: 'Hye Eun Yi', 심수봉: 'Sim Soo Bong',
    정수라: 'Jung Soo Ra', 최백호: 'Choi Baek Ho', 조영남: 'Cho Young Nam', 나미: 'Nami', 강수지: 'Kang Susie', RM: 'RM', 진: 'Jin', 슈가: 'SUGA', 제이홉: 'j-hope', 지민: 'Jimin',
    뷔: 'V', 정국: 'Jung Kook', 태양: 'TAEYANG', 로꼬: 'Loco', 그레이: 'GRAY', 정은지: 'Jung Eun Ji', 솔라: 'Solar', 문별: 'Moon Byul', 휘인: 'Whee In', '이달의 소녀': 'LOONA',
    아이린: 'IRENE', 웬디: 'WENDY', 슬기: 'SEULGI', 조이: 'JOY', 리사: 'LISA', 로제: 'ROSE', 제니: 'JENNIE', 지수: 'JISOO', 대성: 'D-LITE', 승리: 'SEUNGRI', 탑: 'T.O.P',
    시크릿: 'Secret', 애프터스쿨: 'After School', 레인보우: 'Rainbow', 손담비: 'Son Dam Bi', 티파니: 'Tiffany Young', 현아: 'HyunA', 베이비몬스터: 'BABYMONSTER', 트리플에스: 'tripleS',
    케플러: 'Kep1er', 비비지: 'VIVIZ', 이채연: 'Lee Chae Yeon', 투어스: 'TWS', 하츠투하츠: 'Hearts2Hearts', 아이들: '(G)I-DLE', 앤팀: '&TEAM', 티오원: 'TO1',
    '엑스디너리 히어로즈': 'Xdinary Heroes', '올데이 프로젝트': 'ALLDAY PROJECT', 새소년: 'SE SO NEON', 쏜애플: 'Thornapple', 국카스텐: 'Guckkasten', 넬: 'NELL', 페퍼톤스: 'Peppertones',
    '브로콜리 너마저': 'Broccoli, You Too?', '장기하와 얼굴들': 'Jang Ki Ha and the Faces', 윤도현밴드: 'YB', '언니네 이발관': 'Sister\'s Barbershop', 검정치마: 'The Black Skirts',
    아도이: 'ADOY', 이날치: 'Leenalchi', '버스커 버스커': 'Busker Busker', 적재: 'Jukjae', 이승윤: 'Lee Seung Yoon', 실리카겔: 'Silica Gel', 옥상달빛: 'Rooftop Moonlight',
    어반자카파: 'Urban Zakapa', 마이앤트메리: 'My Aunt Mary', 원슈타인: 'Wonstein', 지누션: 'Jinusean', 샵: 'S#arp', 브아걸: 'Brown Eyed Girls', 백지영: 'Baek Ji Young',
    이현도: 'Lee Hyun Do', 솔리드: 'Solid', 빈지노: 'Beenzino', '사이먼 도미닉': 'Simon Dominic', 도끼: 'Dok2', 비와이: 'BewhY', 팔로알토: 'Paloalto', 타블로: 'Tablo',
    조PD: 'Jo PD', 개코: 'Gaeko', 딘: 'DEAN', 창모: 'Changmo', 이영지: 'Lee Young Ji', 블락비: 'Block B', 오혁: 'OHHYUK', 빌리아일리시: 'Billie Eilish',
    '빌리 아일리시': 'Billie Eilish', 이하이: 'LEE HI', 다비치: 'Davichi', 소유: 'SOYOU', 박재범: 'Jay Park', 유나: 'YUNA', 시은: 'Sieun',
});

// 3차: 일본 가수 (한국어 표기 → 영문/로마자 표기)
Object.assign(ALIAS, {
    요아소비: 'YOASOBI', 아도: 'Ado', '요네즈 켄시': 'Kenshi Yonezu', '킹 누': 'King Gnu', '오피셜 히게단 디즘': 'Official HIGE DANdism', '미세스 그린 애플': 'Mrs. GREEN APPLE',
    '후지이 카제': 'Fujii Kaze', 이브: 'Eve', 요루시카: 'Yorushika', 아이묭: 'Aimyon', 래드윔프스: 'RADWIMPS', '호시노 겐': 'Gen Hoshino', '크리피 넛츠': 'Creepy Nuts',
    바운디: 'Vaundy', 사카나액션: 'Sakanaction', '아시안 쿵푸 제너레이션': 'ASIAN KUNG-FU GENERATION', 스피츠: 'Spitz', '우타다 히카루': 'Hikaru Utada', 에이머: 'Aimer',
    레올: 'Reol', 이키모노가카리: 'Ikimono-gakari', 누자베스: 'Nujabes', 유이: 'YUI', '키타니 타츠야': 'Tatsuya Kitani',
});
